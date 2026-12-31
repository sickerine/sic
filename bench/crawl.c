/* The crawlers of pages.py: many clients, each asking for one page after another over connections it keeps open.

   crawl PORT CLIENTS CORES QUESTIONS PAGES REPLIES

   CORES names one processor per thread, such as 28,29,30,31. QUESTIONS holds the pages: how many, then for each the number of its
   requests and for each request its length and its bytes, numbers as 32 bits. The first request of a page goes alone, the others
   follow together once its reply is there. Then it takes orders on standard input and answers each with a line:

   run RAMP SECONDS    every client asks page after page, round and round. Pages that ended within SECONDS after RAMP count
   once COUNT          every client asks for the next of COUNT pages until none is left

   A line has the start and the end (CLOCK_MONOTONIC_RAW), the pages that count, and the largest share of the time that a thread was
   busy with replies. PAGES gets a number and the seconds it took for each page that counts, REPLIES the first replies to each page. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/epoll.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

enum { MOST = 3 };
typedef struct { uint32_t requests, size[MOST]; const char *body[MOST]; } Page;
typedef struct { double began; uint32_t page; int open, sent, socket[2]; } Client;
typedef struct { Client *client; int fd, request, busy; char *data; size_t have, room, need; } Link;
typedef struct { uint32_t page; double took; } Took;
typedef struct { pthread_t id; int core, first, count, links; Link *link; Client *client; Took *took; size_t tooks, room; double busy, last; } Thread;

static Page *pages;
static uint32_t total;
static _Atomic uint32_t *seen; /* one bit per request whose first reply is kept */
static _Atomic uint64_t next;
static uint64_t offset, limit;
static double start_at, count_from, stop_at;
static int port, clients, threads, wide = 1, rounds;
static FILE *replies;
static pthread_mutex_t writing = PTHREAD_MUTEX_INITIALIZER;
static pthread_barrier_t gate, done;

static void fail(const char *what) { fprintf(stderr, "crawl: %s: %s\n", what, strerror(errno)); exit(1); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC_RAW, &t); return t.tv_sec + t.tv_nsec / 1e9; }

static void ask(Link *link, int request) {
    Page *page = &pages[link->client->page];
    link->request = request, link->busy = 1, link->have = link->need = 0;
    for (uint32_t at = 0; at < page->size[request];) {
        ssize_t n = send(link->fd, page->body[request] + at, page->size[request] - at, MSG_NOSIGNAL);
        if (n < 0 && errno != EAGAIN) fail("send");
        if (n > 0) at += n;
    }
}

/* Whether all of a reply is there. A length is told, or the reply comes in chunks and ends with an empty one. */
static int whole(Link *link) {
    if (!link->need) {
        char *end = memmem(link->data, link->have, "\r\n\r\n", 4);
        if (!end) return 0;
        size_t head = end + 4 - link->data;
        link->need = 1;
        for (char *line = memchr(link->data, '\n', head); line && line < end; line = memchr(line + 1, '\n', end + 4 - line - 1))
            if (!strncasecmp(line + 1, "content-length:", 15)) { link->need = head + strtoul(line + 16, 0, 10); break; }
    }
    if (link->need > 1) return link->have >= link->need;
    return link->have > 5 && !memcmp(link->data + link->have - 5, "0\r\n\r\n", 5);
}

static int begin(Thread *t, Client *c) {
    uint64_t n = atomic_fetch_add(&next, 1);
    if (n >= limit) return 0;
    Link *link = &t->link[(c - t->client) * wide];
    c->page = (offset + n) % total, c->open = 1, c->sent = 1, c->began = now();
    ask(link, 0);
    return 1;
}

/* A reply is there. Returns whether this client still has something to wait for. */
static int answered(Thread *t, Link *link) {
    Client *c = link->client;
    Page *page = &pages[c->page];
    double at = now();
    link->busy = 0, c->open--;
    if (link->have < 12 || memcmp(link->data + 9, "200", 3)) {
        fprintf(stderr, "crawl: page %u, request %d: %.*s\n", c->page, link->request, (int)(link->have < 600 ? link->have : 600), link->data);
        exit(1);
    }
    uint32_t bit = 1u << link->request;
    int first = !(atomic_load_explicit(&seen[c->page], memory_order_relaxed) & bit) && !(atomic_fetch_or(&seen[c->page], bit) & bit);
    int more = c->sent == 1 && page->requests > 1;
    char *data = link->data;
    uint32_t top[3] = {c->page, link->request, link->have};
    if (first) { link->data = malloc(link->room); if (!link->data) fail("memory"); }
    if (more) {
        Link *own = &t->link[(c - t->client) * wide];
        for (uint32_t i = 1; i < page->requests; i++) c->open++, c->sent++, ask(own + i - 1, i);
    } else if (!c->open) {
        if (at >= count_from && at <= stop_at) {
            if (t->tooks == t->room) { t->room = t->room ? 2 * t->room : 4096; if (!(t->took = realloc(t->took, t->room * sizeof(Took)))) fail("memory"); }
            t->took[t->tooks++] = (Took){c->page, at - c->began};
        }
        t->last = at;
        if (at >= stop_at || !begin(t, c)) c->open = 0;
    }
    if (first) {
        pthread_mutex_lock(&writing);
        if (fwrite(top, 4, 3, replies) != 3 || fwrite(data, 1, top[2], replies) != top[2]) fail("writing replies");
        pthread_mutex_unlock(&writing);
        free(data);
    }
    return c->open > 0;
}

static void *work(void *arg) {
    Thread *t = arg;
    cpu_set_t only;
    CPU_ZERO(&only);
    CPU_SET(t->core, &only);
    if (sched_setaffinity(0, sizeof only, &only)) fail("processor");
    int poll = epoll_create1(0);
    t->links = t->count * wide, t->link = calloc(t->links + 1, sizeof(Link)), t->client = calloc(t->count + 1, sizeof(Client));
    for (int i = 0; i < t->links; i++) {
        Link *l = &t->link[i];
        struct sockaddr_in to = {.sin_family = AF_INET, .sin_port = htons(port), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
        int one = 1;
        l->client = &t->client[i / wide], l->room = 1 << 16, l->data = malloc(l->room);
        if ((l->fd = socket(AF_INET, SOCK_STREAM, 0)) < 0 || connect(l->fd, (void *)&to, sizeof to)) fail("connect");
        setsockopt(l->fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
        fcntl(l->fd, F_SETFL, O_NONBLOCK);
        struct epoll_event e = {.events = EPOLLIN, .data.ptr = l};
        if (epoll_ctl(poll, EPOLL_CTL_ADD, l->fd, &e)) fail("epoll");
        if (i % 50 == 49) usleep(20000);
    }
    struct epoll_event events[256];
    for (;;) {
        pthread_barrier_wait(&gate);
        t->busy = t->last = 0, t->tooks = 0;
        int open = 0;
        for (int i = 0; i < t->count; i++) open += begin(t, &t->client[i]);
        while (open) {
            /* Never sleeps, so that waking up isn't part of what an engine takes. */
            int n = epoll_wait(poll, events, 256, 0);
            if (n < 0 && errno != EINTR) fail("epoll_wait");
            if (n <= 0) {
                if (now() > stop_at + 120) { errno = ETIMEDOUT; fail("no reply for two minutes"); }
                continue;
            }
            double from = now();
            for (int i = 0; i < n; i++) {
                Link *l = events[i].data.ptr;
                if (l->room - l->have < 1 << 15 && !(l->data = realloc(l->data, l->room *= 2))) fail("memory");
                ssize_t got = recv(l->fd, l->data + l->have, l->room - l->have, 0);
                if (got < 0 && errno == EAGAIN) continue;
                if (got <= 0 || !l->busy) { errno = got ? errno : ECONNRESET; fail("the server closed a connection"); }
                l->have += got;
                if (whole(l) && !answered(t, l)) open--;
            }
            t->busy += now() - from;
        }
        pthread_barrier_wait(&done);
    }
    return 0;
}

int main(int count, char **args) {
    if (count != 7) return fputs("crawl PORT CLIENTS CORES QUESTIONS PAGES REPLIES\n", stderr), 2;
    port = atoi(args[1]), clients = atoi(args[2]);
    int cores[256], f = open(args[4], O_RDONLY);
    for (char *at = strtok(args[3], ","); at && threads < clients && threads < 256; at = strtok(0, ",")) cores[threads++] = atoi(at);
    struct stat info;
    if (f < 0 || fstat(f, &info)) fail(args[4]);
    const char *at = mmap(0, info.st_size, PROT_READ, MAP_PRIVATE | MAP_POPULATE, f, 0);
    if (at == MAP_FAILED) fail(args[4]);
    memcpy(&total, at, 4), at += 4;
    pages = calloc(total, sizeof(Page)), seen = calloc(total, sizeof *seen);
    for (uint32_t i = 0; i < total; i++) {
        memcpy(&pages[i].requests, at, 4), at += 4;
        if (pages[i].requests < 1 || pages[i].requests > MOST) { errno = EINVAL; fail("questions"); }
        if (pages[i].requests == MOST) wide = 2;
        for (uint32_t k = 0; k < pages[i].requests; k++) memcpy(&pages[i].size[k], at, 4), pages[i].body[k] = at + 4, at += 4 + pages[i].size[k];
    }
    FILE *out = fopen(args[5], "wb");
    if (!out || !(replies = fopen(args[6], "wb"))) fail("output");
    setvbuf(replies, 0, _IOFBF, 1 << 22);
    pthread_barrier_init(&gate, 0, threads + 1), pthread_barrier_init(&done, 0, threads + 1);
    Thread *all = calloc(threads, sizeof(Thread));
    for (int i = 0, first = 0; i < threads; i++) {
        all[i].core = cores[i], all[i].first = first, all[i].count = (clients - first + threads - i - 1) / (threads - i), first += all[i].count;
        if (pthread_create(&all[i].id, 0, work, &all[i])) fail("thread");
    }
    char line[256];
    puts("ready"), fflush(stdout);
    while (fgets(line, sizeof line, stdin)) {
        double ramp, seconds;
        unsigned long some;
        offset += rounds++ ? (limit == UINT64_MAX ? atomic_load(&next) : limit) : 0;
        atomic_store(&next, 0);
        start_at = now();
        if (sscanf(line, "run %lf %lf", &ramp, &seconds) == 2) limit = UINT64_MAX, count_from = start_at + ramp, stop_at = count_from + seconds;
        else if (sscanf(line, "once %lu", &some) == 1) limit = some, count_from = start_at, stop_at = start_at + 1e6;
        else { errno = EINVAL; fail("order"); }
        printf("began %.9f\n", start_at), fflush(stdout);
        pthread_barrier_wait(&gate), pthread_barrier_wait(&done);
        size_t took = 0;
        double busy = 0, last = 0;
        for (int i = 0; i < threads; i++) {
            Thread *t = &all[i];
            took += t->tooks, last = t->last > last ? t->last : last, busy = t->busy > busy ? t->busy : busy;
            for (size_t k = 0; k < t->tooks; k++) if (fwrite(&t->took[k].page, 4, 1, out) != 1 || fwrite(&t->took[k].took, 8, 1, out) != 1) fail("writing pages");
        }
        if (fflush(out) || fflush(replies)) fail("writing");
        double from = limit == UINT64_MAX ? count_from : start_at, end = limit == UINT64_MAX ? stop_at : last;
        printf("done %.9f %.9f %zu %.4f\n", from, end, took, busy / (last - start_at)), fflush(stdout);
    }
    return 0;
}
