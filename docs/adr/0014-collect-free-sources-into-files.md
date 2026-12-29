# Trend data is collected from three sources into files

`serve` saves raw data every day from Hacker News (as news), the Google Trends
"Trending now" RSS feed and, with an optional key, the YouTube Data API. These
are the sources whose terms permit free automated access as far as could be
checked. Reddit is left out because, by secondary sources, its API needs explicit
approval, so there is no free access that can simply be used, and GDELT because
its terms could not be found. The terms are listed in
[collection.md](../collection.md#terms).

YouTube's developer policies forbid deriving data or metrics from what its API
gives and storing statistics for more than 30 days. So its files hold the raw
figures without growth, and every collection is deleted after 28 days.

The data is kept as one JSON file per source and collection under
`DATA_DIR/collected`, not in `memory/` and not in the database. The backup takes
`memory/` and every table, and this data is bulky, soon obsolete and must not
outlive its limit in old backups.
