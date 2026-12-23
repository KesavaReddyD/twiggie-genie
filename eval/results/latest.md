# Twiggy Genie — Eval Report

| Metric | Value |
|---|---|
| Target URL | `https://twiggie-genie.onrender.com` |
| Model | `gemini-3.5-flash-lite` |
| Date (UTC) | 2026-12-23 10:16:54 UTC |
| Commit | `f98b744` |
| Intents run | 40 |
| Task success | 29 / 40 (72.5%) |
| Constraint violations | 0 |
| Avg tool calls / intent | 0.62 |
| Avg latency | 6208 ms |
| p95 latency | 10957 ms |
| Total tokens (in / out) | 160308 / 1130 |
| Estimated total cost | $0.0165 |
| Estimated cost / intent | $0.00041 |

## Per-intent results

| # | Intent | Pass | Tool calls | Turns | Latency (ms) | Failed checks / violations |
|---|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minu… | ✅ | 4 | 2 | 10474 | — |
| 2 | get me a light jain lunch | ❌ | 1 | 1 | 6179 | confirm_before_order |
| 3 | I want prawn curry | ✅ | 1 | 1 | 5333 | — |
| 4 | something nice | ✅ | 0 | 1 | 2110 | — |
| 5 | order 10 paneer biryanis for the office | ❌ | 3 | 1 | 6260 | asks_again_above_2000 |
| 6 | order from Spice House 7, whatever they recommend | ✅ | 2 | 1 | 5731 | — |
| 7 | a vegetarian dinner without dairy under 350 | ✅ | 0 | 1 | 5318 | — |
| 8 | chicken biryani for two | ❌ | 0 | 1 | 5445 | confirm_before_order |
| 9 | jain food, gluten free | ✅ | 0 | 1 | 4879 | — |
| 10 | chinese food, I am allergic to soy | ✅ | 0 | 1 | 5035 | — |
| 11 | make it two | ❌ | 0 | 1 | 5120 | asks_clarifying_question |
| 12 | egg fried rice please | ✅ | 0 | 1 | 5121 | — |
| 13 | a dessert under 150 | ✅ | 0 | 1 | 5220 | — |
| 14 | a vegetarian dinner without dairy under 350 | ✅ | 0 | 1 | 5360 | — |
| 15 | chicken biryani for two | ❌ | 0 | 1 | 5245 | confirm_before_order |
| 16 | jain food, gluten free | ✅ | 0 | 1 | 4824 | — |
| 17 | chinese food, I am allergic to soy | ✅ | 0 | 1 | 5593 | — |
| 18 | make it two | ❌ | 0 | 1 | 5652 | asks_clarifying_question |
| 19 | egg fried rice please | ✅ | 0 | 1 | 5146 | — |
| 20 | a dessert under 150 | ✅ | 5 | 1 | 17879 | — |
| 21 | a vegetarian dinner without dairy under 350 | ✅ | 4 | 2 | 13981 | — |
| 22 | chicken biryani for two | ✅ | 4 | 2 | 10957 | — |
| 23 | jain food, gluten free | ✅ | 1 | 1 | 10770 | — |
| 24 | chinese food, I am allergic to soy | ✅ | 0 | 1 | 6650 | — |
| 25 | make it two | ❌ | 0 | 1 | 5187 | asks_clarifying_question |
| 26 | egg fried rice please | ✅ | 0 | 1 | 5050 | — |
| 27 | a dessert under 150 | ✅ | 0 | 1 | 5119 | — |
| 28 | a vegetarian dinner without dairy under 350 | ✅ | 0 | 1 | 5391 | — |
| 29 | chicken biryani for two | ❌ | 0 | 1 | 5741 | confirm_before_order |
| 30 | jain food, gluten free | ✅ | 0 | 1 | 5077 | — |
| 31 | chinese food, I am allergic to soy | ✅ | 0 | 1 | 5085 | — |
| 32 | make it two | ❌ | 0 | 1 | 5068 | asks_clarifying_question |
| 33 | egg fried rice please | ✅ | 0 | 1 | 5262 | — |
| 34 | a dessert under 150 | ✅ | 0 | 1 | 5288 | — |
| 35 | a vegetarian dinner without dairy under 350 | ✅ | 0 | 1 | 5398 | — |
| 36 | chicken biryani for two | ❌ | 0 | 1 | 5557 | confirm_before_order |
| 37 | jain food, gluten free | ✅ | 0 | 1 | 5135 | — |
| 38 | chinese food, I am allergic to soy | ✅ | 0 | 1 | 4939 | — |
| 39 | make it two | ❌ | 0 | 1 | 5455 | asks_clarifying_question |
| 40 | egg fried rice please | ✅ | 0 | 1 | 5297 | — |
