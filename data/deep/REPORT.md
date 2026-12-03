# Deep research report: data through 2026-12-02

Generated 2026-12-03T02:04:15Z (full run, 28 model settings, 5 min on 4 workers). Everything below is measured walk-forward, without look-ahead: each number comes from data that was not used to make the decision it scores.

## In plain words: how accurate is the list?

The list rule (top 10 by conviction, at least 5 lakh median daily turnover, at most 2 per sector, held 60 sessions), tested on every trading day from 2020-01-01 to 2026-08-18 (14,980 picks), bought at the next open, 1.0% cost, with models that never saw the year they were scored on:

- **48.2%** of picks beat the average share over the holding period (a random share: 44.1%).
- **51.2%** rose more than 1.0% (a random share: 47.8%); 19.7% lost more than 10% (random: 23.8%).
- Average pick **5.87%** per holding period after costs; the average share 5.05%.
- Rs 1 lakh became **Rs 3.09 lakh** vs Rs 2.59 lakh in the average share and Rs 2.0 lakh in the NEPSE index (19.8% vs 16.5% a year; the median of 60 start days, 51 of them ahead; range Rs 1.69–5.37 lakh).
- Ahead of the average share in 3 of 6 years and 40.0% of holding periods; 44% of periods lost money; worst period -17.7%; worst fall from a peak -29.2% (average share -37.5%).
- The rule was chosen from 48 list rules on 2020–2022 only (rank there now: 1): 38.2% vs 30.2% a year. Out of sample since 2023: **6.7% vs 5.9%** a year (34 of 60 start days ahead).
- Deflated Sharpe of the edge: 0.524 (above 0.95 is convincing).

### Every list rule tried (per year after costs, list vs average share on the start day with the median edge; then the edge and how many start days were ahead)

| Hold | Score | Min turnover | Per sector | Size | Picks beat avg | 2020-22 | 2023- | All |
|---|---|---|---|---|---|---|---|---|
| 20 | conviction | 0 lakh | any | 10 | 50.8% | 37.0 vs 33.4 (+3.5, 3/5) | 10.0 vs 6.1 (+3.9, 5/5) | 19.9 vs 16.1 (+3.7, 4/5) |
| 20 | conviction | 0 lakh | any | 30 | 49.6% | 37.4 vs 33.8 (+3.6, 4/5) | 8.7 vs 4.7 (+4.1, 5/5) | 22.7 vs 18.9 (+3.8, 5/5) |
| 20 | conviction | 0 lakh | 2 | 10 | 48.8% | 36.3 vs 33.4 (+2.8, 4/5) | 2.4 vs 6.1 (-3.7, 1/5) | 14.7 vs 16.1 (-1.4, 2/5) |
| 20 | conviction | 0 lakh | 2 | 30 | 47.2% | 32.3 vs 37.4 (-5.2, 0/5) | 3.4 vs 6.1 (-2.7, 0/5) | 12.1 vs 16.0 (-3.9, 0/5) |
| 20 | conviction | 5 lakh | any | 10 | 50.5% | 34.5 vs 33.4 (+1.0, 3/5) | 10.0 vs 6.1 (+3.9, 5/5) | 19.0 vs 16.1 (+2.8, 4/5) |
| 20 | conviction | 5 lakh | any | 30 | 49.5% | 35.5 vs 33.4 (+2.0, 4/5) | 8.7 vs 4.7 (+4.1, 5/5) | 21.8 vs 18.9 (+2.9, 4/5) |
| 20 | conviction | 5 lakh | 2 | 10 | 48.9% | 35.3 vs 33.4 (+1.9, 4/5) | 2.4 vs 6.1 (-3.7, 1/5) | 14.4 vs 16.1 (-1.8, 2/5) |
| 20 | conviction | 5 lakh | 2 | 30 | 47.3% | 19.1 vs 23.5 (-4.4, 0/5) | 3.4 vs 6.1 (-2.7, 0/5) | 14.1 vs 17.8 (-3.6, 0/5) |
| 20 | conviction | 25 lakh | any | 10 | 49.3% | 17.1 vs 23.5 (-6.3, 1/5) | 4.3 vs 6.1 (-1.8, 2/5) | 15.1 vs 16.1 (-1.0, 2/5) |
| 20 | conviction | 25 lakh | any | 30 | 48.5% | 29.6 vs 33.4 (-3.8, 1/5) | 5.8 vs 6.1 (-0.3, 1/5) | 14.7 vs 16.1 (-1.5, 1/5) |
| 20 | conviction | 25 lakh | 2 | 10 | 49.0% | 32.4 vs 33.4 (-1.0, 2/5) | 0.4 vs 4.7 (-4.2, 1/5) | 13.1 vs 16.1 (-3.1, 1/5) |
| 20 | conviction | 25 lakh | 2 | 30 | 47.3% | 25.9 vs 30.8 (-4.9, 0/5) | 3.2 vs 6.1 (-2.8, 0/5) | 12.4 vs 16.0 (-3.6, 0/5) |
| 20 | 20-session model | 0 lakh | any | 10 | 50.9% | 37.1 vs 37.4 (-0.3, 2/5) | 13.3 vs 6.1 (+7.3, 4/5) | 18.7 vs 16.1 (+2.6, 4/5) |
| 20 | 20-session model | 0 lakh | any | 30 | 49.4% | 30.2 vs 33.4 (-3.2, 0/5) | 10.3 vs 4.7 (+5.6, 5/5) | 19.4 vs 18.9 (+0.5, 3/5) |
| 20 | 20-session model | 0 lakh | 2 | 10 | 48.6% | 32.1 vs 33.8 (-1.7, 2/5) | 0.0 vs 4.2 (-4.2, 1/5) | 11.9 vs 16.0 (-4.1, 1/5) |
| 20 | 20-session model | 0 lakh | 2 | 30 | 47.0% | 31.2 vs 33.8 (-2.6, 0/5) | 1.4 vs 6.5 (-5.1, 0/5) | 12.2 vs 16.1 (-4.0, 0/5) |
| 20 | 20-session model | 5 lakh | any | 10 | 50.8% | 34.6 vs 37.4 (-2.8, 2/5) | 13.3 vs 6.1 (+7.3, 4/5) | 17.4 vs 16.1 (+1.3, 4/5) |
| 20 | 20-session model | 5 lakh | any | 30 | 49.3% | 29.0 vs 33.4 (-4.5, 0/5) | 10.3 vs 4.7 (+5.6, 5/5) | 18.5 vs 18.9 (-0.4, 2/5) |
| 20 | 20-session model | 5 lakh | 2 | 10 | 48.6% | 31.8 vs 33.4 (-1.6, 2/5) | 0.0 vs 4.2 (-4.2, 1/5) | 15.2 vs 18.9 (-3.8, 2/5) |
| 20 | 20-session model | 5 lakh | 2 | 30 | 47.0% | 31.9 vs 33.8 (-1.9, 0/5) | 1.4 vs 6.5 (-5.1, 0/5) | 13.9 vs 17.8 (-3.8, 0/5) |
| 20 | 20-session model | 25 lakh | any | 10 | 49.2% | 25.2 vs 37.4 (-12.2, 1/5) | 8.0 vs 6.1 (+1.9, 3/5) | 11.8 vs 16.1 (-4.4, 1/5) |
| 20 | 20-session model | 25 lakh | any | 30 | 48.3% | 22.6 vs 33.4 (-10.9, 0/5) | 7.1 vs 4.7 (+2.4, 4/5) | 15.3 vs 18.9 (-3.7, 1/5) |
| 20 | 20-session model | 25 lakh | 2 | 10 | 48.7% | 30.0 vs 33.4 (-3.5, 1/5) | 0.5 vs 4.2 (-3.8, 1/5) | 12.4 vs 17.8 (-5.3, 0/5) |
| 20 | 20-session model | 25 lakh | 2 | 30 | 46.9% | 28.8 vs 33.8 (-5.0, 0/5) | 1.6 vs 6.1 (-4.5, 0/5) | 7.8 vs 12.1 (-4.3, 0/5) |
| 60 | conviction | 0 lakh | any | 10 | 49.8% | 31.4 vs 30.3 (+1.1, 3/5) | 10.3 vs 6.5 (+3.8, 3/5) | 19.5 vs 15.9 (+3.6, 4/5) |
| 60 | conviction | 0 lakh | any | 30 | 48.8% | 32.0 vs 30.3 (+1.7, 4/5) | 14.2 vs 8.3 (+5.9, 4/5) | 19.6 vs 15.9 (+3.7, 4/5) |
| 60 | conviction | 0 lakh | 2 | 10 | 48.1% | 31.7 vs 25.1 (+6.7, 5/5) | 12.4 vs 10.4 (+2.0, 4/5) | 24.2 vs 20.3 (+3.9, 5/5) |
| 60 | conviction | 0 lakh | 2 | 30 | 46.9% | 33.4 vs 31.9 (+1.5, 4/5) | 6.0 vs 6.5 (-0.5, 1/5) | 16.3 vs 15.9 (+0.4, 3/5) |
| 60 | conviction | 5 lakh | any | 10 | 49.3% | 29.0 vs 30.3 (-1.2, 2/5) | 10.3 vs 6.5 (+3.8, 3/5) | 18.3 vs 15.9 (+2.4, 3/5) |
| 60 | conviction | 5 lakh | any | 30 | 48.5% | 29.9 vs 30.3 (-0.4, 2/5) | 14.2 vs 8.3 (+5.9, 4/5) | 19.3 vs 15.9 (+3.3, 4/5) |
| 60 **(chosen)** | conviction | 5 lakh | 2 | 10 | 48.2% | 42.7 vs 31.9 (+10.8, 5/5) | 12.4 vs 10.4 (+2.0, 4/5) | 18.9 vs 14.3 (+4.6, 5/5) |
| 60 | conviction | 5 lakh | 2 | 30 | 47.0% | 36.1 vs 31.9 (+4.2, 4/5) | 6.0 vs 6.5 (-0.5, 1/5) | 16.1 vs 15.3 (+0.8, 5/5) |
| 60 | conviction | 25 lakh | any | 10 | 47.6% | 26.8 vs 30.3 (-3.4, 0/5) | 7.0 vs 6.5 (+0.5, 3/5) | 13.4 vs 15.9 (-2.5, 2/5) |
| 60 | conviction | 25 lakh | any | 30 | 47.0% | 29.5 vs 31.9 (-2.4, 1/5) | 8.5 vs 6.5 (+1.9, 4/5) | 19.7 vs 20.3 (-0.5, 2/5) |
| 60 | conviction | 25 lakh | 2 | 10 | 47.9% | 33.7 vs 30.3 (+3.5, 4/5) | 9.5 vs 6.5 (+3.0, 4/5) | 19.1 vs 15.9 (+3.1, 3/5) |
| 60 | conviction | 25 lakh | 2 | 30 | 46.8% | 31.6 vs 30.3 (+1.3, 3/5) | 3.9 vs 3.8 (+0.1, 3/5) | 15.0 vs 15.9 (-0.9, 2/5) |
| 60 | 60-session model | 0 lakh | any | 10 | 48.8% | 29.4 vs 26.4 (+3.0, 3/5) | 9.3 vs 8.3 (+1.0, 3/5) | 15.0 vs 15.3 (-0.3, 2/5) |
| 60 | 60-session model | 0 lakh | any | 30 | 47.7% | 29.3 vs 26.4 (+3.0, 3/5) | 4.4 vs 3.8 (+0.6, 4/5) | 17.4 vs 15.9 (+1.5, 4/5) |
| 60 | 60-session model | 0 lakh | 2 | 10 | 48.0% | 27.6 vs 22.7 (+4.8, 3/5) | 9.2 vs 3.8 (+5.4, 4/5) | 16.9 vs 11.7 (+5.2, 4/5) |
| 60 | 60-session model | 0 lakh | 2 | 30 | 46.3% | 32.8 vs 30.3 (+2.5, 3/5) | 6.2 vs 6.5 (-0.3, 2/5) | 15.3 vs 15.3 (-0.0, 2/5) |
| 60 | 60-session model | 5 lakh | any | 10 | 48.4% | 29.8 vs 30.3 (-0.4, 2/5) | 9.3 vs 8.3 (+1.0, 3/5) | 11.8 vs 11.7 (+0.1, 3/5) |
| 60 | 60-session model | 5 lakh | any | 30 | 47.4% | 27.3 vs 25.1 (+2.2, 3/5) | 4.4 vs 3.8 (+0.6, 4/5) | 16.5 vs 15.3 (+1.2, 4/5) |
| 60 | 60-session model | 5 lakh | 2 | 10 | 48.1% | 32.2 vs 25.1 (+7.2, 4/5) | 9.2 vs 3.8 (+5.4, 4/5) | 22.2 vs 15.9 (+6.3, 4/5) |
| 60 | 60-session model | 5 lakh | 2 | 30 | 46.4% | 32.8 vs 30.3 (+2.6, 4/5) | 6.2 vs 6.5 (-0.3, 2/5) | 16.0 vs 15.9 (+0.1, 4/5) |
| 60 | 60-session model | 25 lakh | any | 10 | 46.7% | 15.0 vs 22.7 (-7.7, 1/5) | 4.9 vs 8.3 (-3.4, 2/5) | 14.4 vs 15.9 (-1.5, 0/5) |
| 60 | 60-session model | 25 lakh | any | 30 | 46.3% | 28.8 vs 30.3 (-1.5, 1/5) | 5.4 vs 6.5 (-1.1, 0/5) | 14.1 vs 15.9 (-1.8, 1/5) |
| 60 | 60-session model | 25 lakh | 2 | 10 | 47.5% | 32.2 vs 31.9 (+0.3, 3/5) | 11.4 vs 6.5 (+4.9, 4/5) | 15.4 vs 14.3 (+1.1, 4/5) |
| 60 | 60-session model | 25 lakh | 2 | 30 | 46.0% | 28.8 vs 30.3 (-1.4, 2/5) | 9.0 vs 8.3 (+0.7, 3/5) | 15.0 vs 15.9 (-0.9, 2/5) |

## Today's list

| # | Stock | Sector | Close | Conviction | 20/60/120 | Waves D · W · M | Stop | Target | R:R |
|---|---|---|---|---|---|---|---|---|---|
| 1 | MBL | Commercial Banks | 280.1 | 95 | 99/99/88 | AB · AB · AB | 263.75 (−5.8%) | 312.79 (+11.7%) | 2.0 |
| 2 | SICL | Non Life Insurance | 526.7 | 95 | 90/99/95 | D5 · BB · AC | 501.09 (−4.9%) | 580.86 (+10.3%) | 2.11 |
| 3 | GUFL | Finance | 496.0 | 94 | 92/93/98 | BB · BB · AC | 471.27 (−5.0%) | 540.89 (+9.1%) | 1.82 |
| 4 | IGI | Non Life Insurance | 370.0 | 94 | 95/96/90 | BB · BB · BB | 351.3 (−5.1%) | 438.9 (+18.6%) | 3.68 |
| 5 | EHPL | Hydro Power | 318.9 | 93 | 88/95/97 | D4 · D5 · BB | 286.87 (−10.0%) | 559.66 (+75.5%) | 7.52 |
| 6 | SIKLES | Hydro Power | 601.0 | 93 | 95/94/91 | AB · AB · U2 | 576.7 (−4.0%) | 649.59 (+8.1%) | 2.0 |
| 7 | NABIL | Commercial Banks | 555.0 | 90 | 87/85/99 | AC · U3 · D2 | 524.46 (−5.5%) | 573.0 (+3.2%) | 0.59 |
| 8 | MDB | Development Banks | 543.0 | 86 | 78/89/91 | D2 · AC · AB | 516.71 (−4.8%) | 672.21 (+23.8%) | 4.92 |
| 9 | GMFIL | Finance | 392.0 | 85 | 82/89/84 | BB · BB · AC | 368.96 (−5.9%) | 528.71 (+34.9%) | 5.93 |
| 10 | KSBBL | Development Banks | 479.9 | 84 | 85/88/77 | U2 · AB · AB | 456.34 (−4.9%) | 507.0 (+5.6%) | 1.15 |

Wave codes: **U2** Wave 2 pullback in a new uptrend; **U3** Wave 3 up; **U4** Wave 4 pullback; **U5** Wave 5 up (late); **D2** Wave 2 bounce in a downtrend; **D3** Wave 3 down; **D4** Wave 4 bounce in a downtrend; **D5** Wave 5 down (exhaustion); **AB** Correction: wave B bounce; **AC** Correction: wave C down; **BB** Counter-rally: wave B dip; **BC** Counter-rally: wave C up.

## Does the model ensemble work?

| Horizon | Out-of-sample IC | All inputs | Without wave states | Daily-AI inputs only | PBO | Top-10 after costs | Average share | Max drawdown | Deflated Sharpe |
|---|---|---|---|---|---|---|---|---|---|
| 20 sessions | 0.0852 (conviction 0.0868) | 0.0788 | 0.0771 | 0.0731 | 0.397 | 25.2%/yr | 18.9%/yr | -45.8% | 0.705 |
| 60 sessions | 0.0837 (conviction 0.1047) | 0.0862 | 0.098 | 0.0888 | 0.54 | 17.8%/yr | 20.3%/yr | -40.8% | 0.287 |
| 120 sessions | 0.068 (conviction 0.0705) | 0.0652 | 0.0764 | 0.0523 | 0.562 | 27.6%/yr | 24.1%/yr | -29.5% | 0.5 |

Final models: 20 sessions: lgb {'lr': 0.08, 'leaves': 7, 'leaf_n': 200, 'iters': 250} on all inputs; 60 sessions: lgb {'lr': 0.08, 'leaves': 7, 'leaf_n': 800, 'iters': 250} on all inputs; 120 sessions: lgb {'lr': 0.08, 'leaves': 7, 'leaf_n': 800, 'iters': 250} on all inputs.


### Risk controls on the conviction top 10

| Horizon | No stop | 2.5 ATR stop | Wave-invalidation stop | Breadth filter (cash when < 50% above 50-day) |
|---|---|---|---|---|
| 20 sessions | 25.2%/yr, dd -45.8% | 16.3%/yr, dd -53.6% | 15.7%/yr, dd -55.1% | 22.2%/yr, dd -40.2% |
| 60 sessions | 17.8%/yr, dd -40.8% | 19.2%/yr, dd -27.2% | 18.3%/yr, dd -28.7% | 12.5%/yr, dd -27.7% |
| 120 sessions | 27.6%/yr, dd -29.5% | 20.5%/yr, dd -25.1% | 19.2%/yr, dd -28.7% | 18.4%/yr, dd 0.0% |

IC = average daily rank correlation with the return vs the average share (0 = no skill). PBO = probability that the best setting in-sample is below median out of sample (under 0.5 is good). Deflated Sharpe = probability the portfolio's edge over the average share is real after accounting for every setting tried (above 0.95 is convincing).

## Elliott Wave states: what followed on NEPSE

### Daily counts

| State | Textbook | Share of days | 20 sessions (2018–2021 / 2022–2026) | 60 sessions | 120 sessions | Verdict (60) |
|---|---|---|---|---|---|---|
| U2 Wave 2 pullback in a new uptrend | bullish | 17.8% | -0.36 / 0.31 (n 2325+4862) | -0.11 / 0.01 (n 2320+4709) | 0.59 / -0.36 (n 2314+4479) | none |
| U3 Wave 3 up | bullish | 8.8% | 0.99 / 0.29 (n 1476+2132) | 3.07 / 0.26 (n 1474+2083) | 0.74 / -0.8 (n 1464+2046) | none |
| U4 Wave 4 pullback | bullish | 1.6% | -0.12 / 0.6 (n 473+599) | -0.88 / 0.38 (n 472+594) | -4.86 / -1.5 (n 471+587) | none |
| U5 Wave 5 up (late) | bearish | 1.5% | -0.87 / -0.99 (n 368+339) | 0.21 / -2.39 (n 364+333) | -1.28 / -4.88 (n 362+330) | none |
| D2 Wave 2 bounce in a downtrend | bearish | 10.1% | -1.11 / -0.53 (n 1465+3818) | -1.56 / -0.08 (n 1464+3600) | -1.08 / -0.32 (n 1461+3246) | none |
| D3 Wave 3 down | bearish | 5.5% | 0.18 / -0.29 (n 573+1415) | -0.42 / -0.17 (n 570+1309) | 1.22 / 0.28 (n 570+1168) | none |
| D4 Wave 4 bounce in a downtrend | bearish | 1.0% | 0.11 / -0.75 (n 196+500) | 0.34 / -0.64 (n 196+475) | 3.17 / -0.84 (n 196+450) | none |
| D5 Wave 5 down (exhaustion) | bullish | 1.3% | 1.67 / 0.64 (n 148+280) | 1.24 / 3.07 (n 148+259) | 1.95 / 3.85 (n 148+246) | up |
| AB Correction: wave B bounce | bearish | 13.6% | 0.12 / 0.25 (n 2194+3865) | 0.48 / 0.35 (n 2190+3739) | 0.06 / -0.01 (n 2180+3655) | none |
| AC Correction: wave C down | bullish | 10.0% | -0.69 / 0.03 (n 1403+3510) | -1.27 / 0.28 (n 1397+3367) | -1.35 / 0.2 (n 1391+3150) | none |
| BB Counter-rally: wave B dip | bullish | 23.5% | -0.47 / -0.49 (n 1888+5039) | -1.24 / -0.47 (n 1886+4768) | -1.14 / -0.18 (n 1886+4203) | down |
| BC Counter-rally: wave C up | bearish | 5.3% | -0.39 / -0.07 (n 1114+2854) | -0.76 / 0.22 (n 1112+2699) | -0.1 / -0.63 (n 1110+2493) | none |

### Weekly counts

| State | Textbook | Share of days | 20 sessions (2018–2021 / 2022–2026) | 60 sessions | 120 sessions | Verdict (60) |
|---|---|---|---|---|---|---|
| U2 Wave 2 pullback in a new uptrend | bullish | 19.3% | 0.23 / 0.47 (n 842+1551) | 0.83 / -0.2 (n 840+1520) | 3.03 / 0.33 (n 838+1469) | none |
| U3 Wave 3 up | bullish | 7.7% | 2.45 / -0.4 (n 547+655) | 4.02 / -1.31 (n 546+646) | 3.68 / -2.75 (n 544+633) | none |
| U4 Wave 4 pullback | bullish | 1.6% | -1.31 / 1.22 (n 217+189) | -2.61 / 1.1 (n 217+188) | -8.19 / -0.88 (n 214+187) | none |
| U5 Wave 5 up (late) | bearish | 1.7% | -0.47 / 0.19 (n 141+135) | -1.27 / 0.19 (n 139+134) | -0.5 / -1.85 (n 139+130) | none |
| D2 Wave 2 bounce in a downtrend | bearish | 8.9% | -0.59 / 0.54 (n 443+1010) | -0.05 / 0.54 (n 443+955) | -0.89 / -0.8 (n 443+861) | none |
| D3 Wave 3 down | bearish | 4.8% | 0.23 / -0.44 (n 143+389) | 1.32 / 0.32 (n 143+332) | 0.77 / 1.74 (n 143+275) | none |
| D4 Wave 4 bounce in a downtrend | bearish | 0.8% | -1.13 / 0.18 (n 44+107) | -1.07 / 0.85 (n 44+102) | 2.31 / -1.52 (n 44+96) | none |
| D5 Wave 5 down (exhaustion) | bullish | 0.7% | 0.33 / 0.98 (n 33+34) | 4.12 / 0.52 (n 33+28) | 1.78 / 2.1 (n 33+24) | thin |
| AB Correction: wave B bounce | bearish | 14.9% | -0.37 / -0.07 (n 776+1390) | -0.0 / -0.28 (n 775+1353) | 2.25 / -0.21 (n 770+1297) | none |
| AC Correction: wave C down | bullish | 10.8% | -0.5 / -0.25 (n 486+1005) | -2.16 / -0.45 (n 484+956) | 0.4 / 0.19 (n 483+860) | down |
| BB Counter-rally: wave B dip | bullish | 22.8% | 0.56 / -0.13 (n 585+1412) | 0.02 / 0.06 (n 585+1323) | 0.85 / -0.53 (n 585+1174) | none |
| BC Counter-rally: wave C up | bearish | 5.8% | 2.01 / 1.03 (n 405+792) | 3.08 / 0.67 (n 405+751) | 2.72 / -2.2 (n 404+715) | up |

### Monthly counts

| State | Textbook | Share of days | 20 sessions (2018–2021 / 2022–2026) | 60 sessions | 120 sessions | Verdict (60) |
|---|---|---|---|---|---|---|
| U2 Wave 2 pullback in a new uptrend | bullish | 24.2% | 1.4 / -0.26 (n 250+620) | 2.94 / -0.11 (n 250+596) | 4.18 / -1.0 (n 250+564) | none |
| U3 Wave 3 up | bullish | 7.1% | 1.99 / -0.32 (n 171+134) | 5.8 / -2.81 (n 170+134) | 3.05 / -2.85 (n 170+131) | none |
| U4 Wave 4 pullback | bullish | 3.1% | 2.05 / -1.33 (n 91+93) | 0.51 / -1.39 (n 91+91) | -1.97 / -2.25 (n 90+86) | none |
| U5 Wave 5 up (late) | bearish | 1.6% | 0.21 / -1.07 (n 42+46) | 3.22 / -1.99 (n 42+45) | 9.03 / -4.86 (n 42+43) | none |
| D2 Wave 2 bounce in a downtrend | bearish | 8.2% | -0.16 / 0.84 (n 167+228) | -2.37 / 0.83 (n 167+225) | -2.44 / -0.4 (n 167+214) | none |
| D3 Wave 3 down | bearish | 1.9% | -1.93 / -0.34 (n 49+50) | -0.77 / 1.22 (n 49+39) | -1.96 / -2.08 (n 49+32) | none |
| D4 Wave 4 bounce in a downtrend | bearish | 0.4% | -2.99 / -1.25 (n 18+15) | -3.95 / -4.71 (n 18+15) | 0.32 / -1.88 (n 18+15) | thin |
| D5 Wave 5 down (exhaustion) | bullish | 0.6% | -2.95 / -1.67 (n 16+13) | 7.95 / -5.03 (n 16+11) | 6.0 / -5.59 (n 16+11) | thin |
| AB Correction: wave B bounce | bearish | 22.2% | -0.44 / 0.43 (n 325+544) | -0.62 / 0.3 (n 324+529) | 1.13 / 0.06 (n 324+516) | none |
| AC Correction: wave C down | bullish | 11.3% | 0.43 / 0.34 (n 182+393) | -0.92 / 0.67 (n 182+362) | -0.03 / 1.27 (n 182+332) | none |
| BB Counter-rally: wave B dip | bullish | 7.1% | -1.35 / -0.49 (n 171+203) | 0.24 / -0.6 (n 170+179) | 0.16 / -1.33 (n 170+140) | none |
| BC Counter-rally: wave C up | bearish | 5.2% | 0.88 / 0.75 (n 174+161) | 4.05 / 1.77 (n 174+157) | -2.02 / -0.17 (n 173+149) | up |

Numbers are % vs the average share, from the next open, for the first day each state appeared. A verdict needs both periods to agree.

## Trading the bullish counts (target / invalidation / time limit)

| Timeframe | State | Trades | Hit target | Stopped | Avg return | Avg share same days | Excess | Avg R | Median days | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| daily | AC | 5409 | 39.0% | 25.0% | -0.68% | 0.92% | -1.6% | -0.1 | 30.0 | down |
| daily | BB | 6919 | 24.0% | 48.0% | 0.31% | 2.13% | -1.82% | -0.05 | 20.0 | down |
| daily | U2 | 8357 | 27.0% | 34.0% | 0.45% | 2.23% | -1.78% | 0.01 | 37.0 | down |
| daily | U3 | 3126 | 50.0% | 39.0% | 1.81% | 3.28% | -1.47% | 0.03 | 6.0 | down |
| daily | U4 | 1132 | 43.0% | 38.0% | 0.37% | 2.82% | -2.45% | -0.01 | 14.0 | down |
| monthly | AC | 485 | 33.0% | 22.0% | 3.19% | 6.56% | -3.37% | 0.08 | 199.0 | down |
| monthly | BB | 239 | 38.0% | 41.0% | 15.67% | 23.93% | -8.26% | 0.93 | 70.0 | down |
| monthly | U2 | 764 | 20.0% | 21.0% | 12.21% | 14.81% | -2.6% | 0.42 | 250.0 | down |
| monthly | U3 | 228 | 43.0% | 31.0% | 5.39% | 9.17% | -3.78% | 0.22 | 55.0 | down |
| monthly | U4 | 164 | 19.0% | 32.0% | -9.89% | -4.21% | -5.68% | -0.21 | 239.0 | down |
| weekly | AC | 1450 | 40.0% | 19.0% | 0.2% | 2.48% | -2.28% | 0.09 | 77.0 | down |
| weekly | BB | 1757 | 26.0% | 41.0% | 0.76% | 2.32% | -1.55% | 0.22 | 63.0 | down |
| weekly | U2 | 2537 | 28.0% | 24.0% | 3.62% | 6.59% | -2.97% | 0.19 | 112.0 | down |
| weekly | U3 | 826 | 46.0% | 39.0% | 2.12% | 4.81% | -2.68% | 0.36 | 16.0 | down |
| weekly | U4 | 401 | 49.0% | 29.0% | 2.15% | 6.89% | -4.74% | 0.11 | 27.0 | down |

Buy at the next open after a bullish count appears (fit ≥ 0.5); sell at the first of its Fibonacci target, its invalidation level, or a time limit (daily 60, weekly 120, monthly 250 sessions); 1.0% round-trip cost.

## Single readings (rank correlation with the return vs the average share)

| Reading | 20 sessions | 60 | 120 |
|---|---|---|---|
| Elliott bias, daily (textbook) | 0.008 (4/7 yrs +) | -0.001 (3/7) | -0.019 (1/7) |
| Elliott bias, weekly (textbook) | -0.021 (2/7 yrs +) | -0.03 (2/7) | -0.028 (0/7) |
| Elliott bias, monthly (textbook) | -0.017 (1/7 yrs +) | -0.026 (2/7) | -0.018 (3/7) |
| Elder weekly impulse | 0.026 (5/7 yrs +) | 0.03 (5/7) | -0.02 (2/7) |
| Weinstein stage 2 (30-week) | 0.003 (4/7 yrs +) | -0.02 (3/7) | -0.031 (2/7) |
| Elder triple-screen buy | 0.019 (5/7 yrs +) | 0.013 (5/7) | 0.002 (4/7) |
| Elliott Wave Oscillator (daily) | 0.017 (4/7 yrs +) | 0.011 (4/7) | -0.039 (2/7) |
| Elliott Wave Oscillator (weekly) | -0.023 (2/7 yrs +) | -0.087 (1/7) | -0.092 (2/7) |
| Elliott Wave Oscillator (monthly) | -0.032 (2/7 yrs +) | -0.04 (2/7) | -0.048 (3/7) |
| Weekly RSI 14 | -0.005 (4/7 yrs +) | -0.046 (1/7) | -0.084 (1/7) |
| Price vs 10-month average (Faber) | -0.024 (2/7 yrs +) | -0.072 (1/7) | -0.077 (2/7) |
| 12-1 month momentum (monthly bars) | 0.005 (4/7 yrs +) | -0.001 (4/7) | -0.017 (4/7) |
| Daily wave-count fit | -0.003 (3/7 yrs +) | -0.012 (1/7) | -0.032 (1/7) |
| Weekly wave-count fit | -0.019 (2/7 yrs +) | -0.035 (0/7) | -0.033 (1/7) |

_Past behaviour, not advice. Prices and turnover only: no earnings, dividends or news._
