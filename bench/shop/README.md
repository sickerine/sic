# A big shop

Prices and stock change all the time while many people search: sic, Meilisearch 1.60.1 and Elasticsearch 9.5.5 side by side.

## Data

Products and questions are from Amazon's [Shopping Queries Dataset](https://github.com/amazon-science/esci-data) (Reddy et al., 2022), which is licensed under Apache-2.0 according to its `LICENSE` and README. `prepare.py` downloads it and checks its hash; none of it is in this repository. It has 1.8 million products in English, Spanish and Japanese, without prices, and 130,652 questions that people asked.

- **Made from a seed:** price, stock, rating and number of reviews. One product in eight is sold out.
- **Two million products** are all there are and some of them again under another number, as offers of others.
- **A smaller shop** has the products that belong to the first questions, so that these find something.
- **Texts** are title, brand, colour and bullet points. The long descriptions are left out.
- **One question in five** gets a typo: a wrong, missing, doubled or swapped letter in a word of six letters or more.

## Questions

All words have to occur, each in any of the four texts and with typos, the last one also as the beginning of a word. 20 products are shown.

| Kind | Share | Besides the words |
|---|---:|---|
| plain | 15% | – |
| stock | 30% | only what's in stock |
| brand | 20% | in stock, one brand, a highest price |
| facets | 20% | in stock, with counts of brands, colours and ratings |
| price | 15% | in stock, cheapest first |

They're asked at fixed times, and an answer's time counts from when the question was due. So a server that falls behind can't hide it.

## Changes

Seven in ten are a new price, the others a new stock, which can sell out or come back. They're partial updates: `PUT /indexes/docs/documents`, and `update` in a `_bulk` request. Each sender has products of its own, so the last value sent is the one that has to be there. In the end 300 products and four counts by price and stock are compared with the script's own books.

- **Visible:** from sending the change of one product until a search that filters by its number and the new price shows it, for all engines alike. An answer to the change itself doesn't count. The search is repeated without a pause.
- **Held:** the rate at which the engine is never more than five seconds behind. Some gather changes for seconds and do them together, so give `--hold` a minute: in less, one that slowly falls behind isn't noticed.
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

    prepare.py FOLDER 100000
    race.py load ENGINE STORE FOLDER 100000
    race.py run ENGINE STORE FOLDER 100000 --batch 100 --rates 1000 10000

The server gets three quarters of the cores given with `taskset`, the clients the rest, and 8 GB of memory with cached files included.

`load --searched all` leaves `searchableAttributes` at `["*"]`, as sic and Meilisearch have it by themselves. Then prices and stock are words that can be searched too, and each change of them changes the lists of words. Without it only the four texts are searched. Elasticsearch has one way: its numbers aren't searched as words.

`--connections` is how many each sender has, and `--window` how many requests may wait while the most changes a second are looked for. Meilisearch does more at once if more wait.

`--hold` is how long changes and searches run together. With each minute of it come its own times of searches and changes and how many requests waited, so a server that slowly falls behind is seen. `--alone` is how long the searches run without changes before that, and `--changed FILE` keeps what the store has, for another run on it.
