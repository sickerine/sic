# A big shop

Prices and stock change all the time while many people search: sic, Meilisearch 1.60.2 and Elasticsearch 9.5.5 side by side.

## Data

Products and questions are from Amazon's [Shopping Queries Dataset](https://github.com/amazon-science/esci-data) (Reddy et al., 2022), which is licensed under Apache-2.0 according to its `LICENSE` and README. `prepare.py` downloads it and checks its hash; none of it is in this repository. It has 1.8 million products in English, Spanish and Japanese, without prices, and 130,652 questions that people asked.

- **Made from a seed:** price, stock, rating and number of reviews. One product in eight is sold out.
- **Two million products** are all there are and some of them again under another number, as offers of others.
- **A smaller shop** has the products that belong to the first questions, so that these find something.
- **Texts** are title, brand, colour and bullet points. The long descriptions are left out.
- **One question in five** gets a typo: a wrong, missing, doubled or swapped letter in a word of six letters or more.

## Questions

All words have to occur, each in any of the four texts, or in an offer where a product has one, and with typos, the last one also as the beginning of a word. 20 products are shown.

| Kind | Share | Besides the words |
|---|---:|---|
| plain | 15% | – |
| stock | 30% | only what's in stock |
| brand | 20% | in stock, one brand, a highest price |
| facets | 20% | in stock, with counts of brands, colours and ratings |
| price | 15% | in stock, cheapest first |

They're asked at fixed times, and an answer's time counts from when the question was due. So a server that falls behind can't hide it.

## Changes

Seven in ten are a new price, the others a new stock, which can sell out or come back. They're partial updates: `PUT /indexes/docs/documents`, and `update` in a `_bulk` request. With `--kinds` there's one kind after the other instead:

| Kind | What changes | Seen when |
|---|---|---|
| price | the price | a search shows it |
| label | the colour | a search shows it, and one for a word that only it has finds the product |
| text | one word of the bullet points | the same |
| field | an offer that comes, or goes again | the same, or the word finds nothing any more |
| whole | the price, sent with all of the product, which replaces it | a search shows it |
| delete | the product is deleted | no search shows it |

Each sender has products of its own, so the last value sent is the one that has to be there. In the end 300 products, 300 of those deleted and four counts by price and stock are compared with the script's own books.

- **Visible:** 18 times a second the change of a single product is due, at times fixed before. It counts from then until a search shows what's new, for all engines alike. An answer to the change itself doesn't count. One search asks for all products that weren't seen yet, and is repeated without a pause. After a minute it gives up on one, which counts as a minute; `never seen` tells how many.
- **Held:** the rate at which the engine is never more than five seconds behind. Some gather changes for seconds and do them together, so give `--hold` a minute: in less, one that slowly falls behind isn't noticed. This rule was chosen after first results had been seen. The one before was at most one second behind at the end; by it Meilisearch held none of the rates tried on it, since it does many changes together. The result by that rule is given too, as `one second at the end`.
- **Fell behind:** while people search, a run ends early once the changes that wait have grown for five minutes in a row, each minute's average above the one before, and are more than five seconds' worth. It also ends if the last changes aren't done five minutes after they were due. Then nothing more is sent, and what waits has fifteen minutes to be done. The result is the rate reached until the last changes that were done. If some still wait, it says "or more", as a batch in the works doesn't count, and nothing is compared. This was set before any engine had run with it. A run has to be longer than six minutes for the first part. If all is done within the fifteen minutes and there are more `--kinds`, it goes on with the next.
- **Processor time and bytes** are those of the whole server until it's at rest, joins included.

## The same promises

| | sic | Meilisearch | Elasticsearch |
|---|---|---|---|
| On the disk | when the task is answered | when the task is answered | when the request is answered: `translog.durability: request` |
| Seen by searches | when the task is done | when the task is done | at the next refresh: `refresh_interval: 100ms` |
| A change seen by one search is seen by all | yes | yes | yes, there's one shard without copies |

Elasticsearch refreshes every second by itself. With 100 ms it's as quick as the others are meant to be, which costs it processor time. With `--refresh asked` it refreshes every second, and at once for the changes whose time until they're seen is measured, which ask for it with `refresh=true`. That's the least work for it, but the other changes are only seen after up to a second. Its loading runs without refreshes and with a log that isn't synced for each request, as its documentation advises.

Differences that remain: Elasticsearch looks for typos with `fuzziness: AUTO:5,9`, the word lengths of the others, but ranks by BM25 and doesn't compare in the same way. It stores the whole documents, as they do.

## Running it

All of it, with one command and one summary, once on a machine with the network and then wherever it's measured:

    whole.py fetch FOLDER
    whole.py race FOLDER

It takes 500,000 products and three rounds of six runs: each engine with the four texts, sic and Meilisearch also with all fields searched, and Elasticsearch with both ways to refresh. `FOLDER/summary.md` is written anew after each run, and the same command goes on after a stop. It needs Linux on x86-64, Python 3.11, and Blood with Clang 16 or newer and lld. `fetch` needs git and the network, `race` neither of them, nor root. Without root or control groups nothing limits an engine's memory, and the summary says so. Give it a machine of its own, 12 cores, 24 GB of memory, 60 GB on a local SSD and four hours.

Three of the 12 cores are for the clients. In a try with sic and Elasticsearch they were busy for at most 49% of the time while an engine got as many changes as it took, without searches, and for at most 13% with 10,000 changes and 100 searches a second. The most changes with searches beside them weren't tried, nor was Meilisearch. The clients held at most 0.9 GB of memory with 500,000 products and 2.7 GB with two million. Building sic took 2.7 GB, before any engine started. The summary tells how busy the clients were.

The big shop has two million products and 10,000 changes a second, for ten minutes with each engine. `fetch` needs the same `--products`:

    whole.py fetch FOLDER --products 2000000
    whole.py race FOLDER --products 2000000 --rates 10000 --seconds 600 --hold 0 --rounds 1 --limit 2400 --cores 8 4

- **Cores:** 16, of which the engine gets 8 and the clients 4, the same for all. 4 are left to nobody. Threads of the same core go to the same side.
- **Memory:** 32 GB. Each engine is meant to have 8 GB, by its own setting: sic and Meilisearch may use two thirds of it for indexing, Elasticsearch half of it for its heap. Where control groups can be made they also hold it to that.
- **Used:** the larger of the engine's shares of memory (PSS) before and after the run. Counting those pages can hold up an engine that maps a file, and a client too, so the clients' are counted after each part. During the run the script checks the high-water mark (VmHWM), disk use, the machine's load and what else ran on its cores each second, or less often if looking takes long.
- **A round counts** if every engine came to the end of its run or fell behind by the rule, everything that was read back is right, the clients used under 80% of their cores, and others took under 5% of the time of its cores in each run. The summary says so for each round. `race` ends with 0 only if all of them count.
- **After a stop** the same command goes on after the last finished run. With `--whole-rounds` all engines run a round again that was stopped in the middle, and what it had is kept in `thrown-away.jsonl`. Where a store doesn't fit on the disk twice, sic and Meilisearch are asked what they have now instead of loading it all again.
- **`--warm`** begins with so many seconds of price changes and searches that don't count, for all engines alike. In a try with 100,000 products and three seconds a kind, Elasticsearch took 2.4 s to show the first kind and a tenth of a second for the third, whatever they were: its program is still being compiled while it runs.
- **`steps.sh`** runs the race on each kind of change in three steps that can be stopped and sent again: `a` finds the rates, `b` is ten minutes of prices, `c` has the rounds. `decide.py` takes the rates of `c` and the better of Elasticsearch's two ways to refresh out of `a`, by rules that were fixed before any number.
- **`--times`** keeps when each search and each looked-for change was due, how long it took, and the bytes the engine read from the disk by second. So a moment at which something else disturbed the machine can be found.

Each kind of change by itself, at 2,000 a second:

    whole.py race FOLDER --products 2000000 --kinds price label text field whole delete --rates 2000 --no-most --hold 0 --rounds 5 --limit 2400

- **Piles up:** at some time more than five seconds' worth of changes wait, and in the last third of the time more than 1.25 times as many as in the middle third. If they pile up from the start, it's 1.5 times as many; if an engine does many together but keeps up, about as many. This was set before any engine had run with it. With several `--rates`, from the lowest up, a kind stops at the first rate at which its changes pile up.
- **Little room:** where a loaded store doesn't fit on the disk twice, all rounds go on with the same one, and with what the round before left in it. Then deleted products stay deleted, so its later rounds have fewer.

One engine at a time:

    prepare.py FOLDER 100000
    race.py load ENGINE STORE FOLDER 100000
    race.py run ENGINE STORE FOLDER 100000 --batch 100 --rates 1000 10000

The server gets three quarters of the cores given with `taskset` and the clients the rest, or as many as `SERVER` and `CLIENTS` say. With control groups the server gets 8 GB of memory with cached files included.

`load --searched all` leaves `searchableAttributes` at `["*"]`, as sic and Meilisearch have it by themselves. Then prices and stock are words that can be searched too, and each change of them changes the lists of words. Without it only the texts are searched. Elasticsearch has one way: its numbers aren't searched as words.

`--connections` is how many each sender has, and `--window` how many requests may wait while the most changes a second are looked for. Meilisearch does more at once if more wait.

`--hold` is how long changes and searches run together. With each minute of it come its own times of searches and changes and how many requests waited, so a server that slowly falls behind is seen. `--alone` is how long the searches run without changes before that, and `--changed FILE` keeps what the store has, for another run on it.
