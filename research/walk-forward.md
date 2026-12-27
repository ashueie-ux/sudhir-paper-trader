# Walk-forward test, 27 December 2026

**Result: keep S0616 as the default.** Across the seven test years it had the smallest worst fall of the three strategies. It also earned the least.

## Seven test years, 2020 to 2026

Each figure is the median of 200 simulations. The yearly results are joined into one path per simulation, and the worst fall is measured on that path.

| Method | Yearly return | Worst fall | Win rate |
|---|---:|---:|---:|
| **S0616** (default) | 20.7% | **20.3%** | 45.5% |
| S0818 | 25.7% | 26.4% | 49.3% |
| S0000 (no stops or loss limit) | **30.0%** | 35.7% | **61.1%** |
| Settings re-chosen every year: lowest past fall | 24.4% | 21.2% | 47.9% |
| Settings re-chosen every year: lowest fall among those earning 20% or more | 26.2% | 21.2% | 46.2% |

S0616 had a smaller joined worst fall than S0818 in all 200 simulations. Year by year it was smaller in five of seven: S0818 did better in 2023 and 2024.

## What it means

- **The stops do their job, at a price.** S0000's 35.7% fall against 20.3% is the protection. About 9 points of yearly return is what it cost in these years.
- **Re-choosing the settings every year is not clearly better for losses.** It earned more than S0616, but its worst fall was about a point larger. It was not adopted.
- **Past rankings are a weak guide.** The link between how settings ranked on worst fall in three training years and in the next year ran from -0.33 to 0.62. For returns it ran from -0.22 to 0.31. This is why a new version must prove itself in paper trading first.

## Method

1. The original replay script and Dhan price snapshot were used, and the six published reference results (1,200 simulations) were reproduced first. All six medians matched for yearly return, worst fall and win rate.
2. 72 settings were defined before the test: stock stop off, 10%, 15%, 20% or 25%, checked daily or monthly; portfolio loss limit off, 15%, 20% or 25%; volatility sizing on or off. Stock selection, 40 positions, the 63-session pause and the 0.20% cost stayed fixed.
3. For each test year, settings were chosen on the three calendar years before it and then run on that year. Every simulation started in cash each January and sold everything on the last day.
4. "Lowest past fall" takes the smallest median fall and breaks ties within 1 point by win rate.

## Limits

- **Only the two yearly methods were tested on years they had not seen.** S0616 and S0818 were originally chosen using data from 2017 to 2026, so their rows are flattering.
- The choice of stock-picking rules also came from this history, so no row is fully unseen. Paper trading from 28 December 2026 is.
- The 200 simulations change the order of buys on one price history. They do not show 200 different markets.
- Some delisted stocks are missing and sector labels are today's.
- These are the research rules: part shares, random ranking noise and no sector cap.

Yearly figures and chosen settings are in [walk-forward.csv](walk-forward.csv).
