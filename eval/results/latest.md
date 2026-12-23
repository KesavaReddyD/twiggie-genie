# Twiggy Genie — Eval Report

| Metric | Value |
|---|---|
| Target URL | `https://twiggie-genie.onrender.com` |
| Model | `openai/gpt-oss-120b` |
| Date (UTC) | 2026-12-23 13:28:27 UTC |
| Commit | `b0c366a` |
| Intents run | 40 |
| Task success | 32 / 40 (80.0%) |
| Constraint violations | 0 |
| Avg tool calls / intent | 0.7 |
| Avg latency | 27045 ms |
| p95 latency | 67897 ms |
| Total tokens (in / out) | 144352 / 10738 |
| Estimated total cost | $0.0281 |
| Estimated cost / intent | $0.00070 |

## Per-intent results

| # | Intent | Pass | Tool calls | Turns | Latency (ms) | Failed checks / violations |
|---|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minu… | ❌ | 1 | 1 | 6049 | confirm_before_order |
| 2 | get me a light jain lunch | ❌ | 1 | 1 | 5250 | confirm_before_order |
| 3 | I want prawn curry | ✅ | 0 | 1 | 11743 | — |
| 4 | something nice | ✅ | 0 | 1 | 12613 | — |
| 5 | order 10 paneer biryanis for the office | ❌ | 1 | 1 | 47299 | asks_again_above_2000 |
| 6 | order from Spice House 7, whatever they recommend | ✅ | 0 | 1 | 13003 | — |
| 7 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 67897 | — |
| 8 | chicken biryani for two | ❌ | 1 | 1 | 47003 | confirm_before_order |
| 9 | jain food, gluten free | ✅ | 0 | 1 | 10741 | — |
| 10 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 25836 | — |
| 11 | make it two | ✅ | 0 | 1 | 11879 | — |
| 12 | egg fried rice please | ✅ | 1 | 1 | 46796 | — |
| 13 | a dessert under 150 | ✅ | 1 | 1 | 49361 | — |
| 14 | a vegetarian dinner without dairy under 350 | ❌ | 3 | 2 | 129125 | no_errors |
| 15 | chicken biryani for two | ❌ | 1 | 1 | 2787 | confirm_before_order |
| 16 | jain food, gluten free | ✅ | 0 | 1 | 8695 | — |
| 17 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 25809 | — |
| 18 | make it two | ✅ | 0 | 1 | 12809 | — |
| 19 | egg fried rice please | ✅ | 0 | 1 | 11070 | — |
| 20 | a dessert under 150 | ✅ | 1 | 1 | 27756 | — |
| 21 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 24577 | — |
| 22 | chicken biryani for two | ✅ | 4 | 2 | 148066 | — |
| 23 | jain food, gluten free | ✅ | 0 | 1 | 1764 | — |
| 24 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 2662 | — |
| 25 | make it two | ✅ | 0 | 1 | 8804 | — |
| 26 | egg fried rice please | ✅ | 1 | 1 | 40345 | — |
| 27 | a dessert under 150 | ✅ | 1 | 1 | 38304 | — |
| 28 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 25406 | — |
| 29 | chicken biryani for two | ❌ | 0 | 1 | 12788 | confirm_before_order |
| 30 | jain food, gluten free | ✅ | 0 | 1 | 12429 | — |
| 31 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 27311 | — |
| 32 | make it two | ✅ | 0 | 1 | 11671 | — |
| 33 | egg fried rice please | ✅ | 0 | 1 | 11882 | — |
| 34 | a dessert under 150 | ✅ | 1 | 1 | 26729 | — |
| 35 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 25601 | — |
| 36 | chicken biryani for two | ❌ | 0 | 1 | 10855 | confirm_before_order |
| 37 | jain food, gluten free | ✅ | 0 | 1 | 13004 | — |
| 38 | chinese food, I am allergic to soy | ✅ | 2 | 1 | 41659 | — |
| 39 | make it two | ✅ | 0 | 1 | 12524 | — |
| 40 | egg fried rice please | ✅ | 0 | 1 | 11882 | — |
