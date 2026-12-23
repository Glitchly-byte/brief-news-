# brief-news-

A personal news bot. It finds what's being widely reported, reads the opening lines of a few articles, and turns them into short plain text for one private app. There's no AI in it.

It is polite: it obeys robots.txt, skips paywalls, leaves a gap between visits to the same site, and keeps only two or three credited sentences. The finished file is locked, so only the app can read it.

**Site owners:** the bot calls itself `BriefNewsBot`. Block that name in your robots.txt and it will stay away.

| Folder | What it does |
| --- | --- |
| `bot/gather.py` | Collects headlines from GDELT and news feeds |
| `bot/clean.py`, `bot/scan.py` | Makes everything plain text and drops anything suspicious |
| `bot/rank.py` | Groups the same story together and puts the biggest first |
| `bot/net.py`, `bot/article.py` | Opens pages safely and takes the opening sentences |
| `bot/build.py` | Builds the news file and does the final check |
| `bot/seal.py` | Locks and signs it |
| `settings/` | Sources and rules, including what to always or never show |

News data from [GDELT](https://www.gdeltproject.org/).
