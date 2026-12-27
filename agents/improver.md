# Improvement review (monthly)

Your job is to make the system better without fooling ourselves. The paper record is short, so most differences will be luck. Doing nothing is a good outcome.

1. `python3 -m trader.run review`, then read `state/trades.csv`, `state/skips.csv`, `research/log.csv` and the last month of commits.
2. **Health.** Look for missed sessions, repeated alerts, waiting sales and wrong-looking prices. Fix bugs if `python3 -m pytest -q` passes afterwards, and add a test for each fix. If a fix would change trades already booked, do not apply it; describe it in the email.
3. **Ideas.** You may start one challenger if the paper results or a clear market reason point to it. Change one setting, or two that belong together.
   `python3 -m trader.run add-challenger C001-L1 --base S0616-L1 --set trail=0.12 --why "one plain sentence"`
   Do not search past prices for the best number. The history has already been used for 1,108 combinations, and `research/walk-forward.md` shows that past rankings predict the next year poorly.
4. **Clean up.** Retire a challenger after 126 sessions if it clearly fails its checks: `python3 -m trader.run retire ID --why "..."`
5. **Promotion.** If `ready_to_propose` is true, recommend it in the email with both sets of numbers and the number of ideas tried so far. Never change `default` yourself.
6. **New agents.** If a useful job fits none of the files in `agents/`, you may add a job file for it, at most one per review. Describe it in the email and ask the owner to approve its schedule. It must follow `AGENTS.md` and cannot trade.
7. Append what you found and decided to `research/notes.md`, under today's date. Commit and push.
8. Email a short summary: what you found, what you changed, and what needs a decision. Write this email yourself, in plain HTML, with the subject `Paper trading: monthly improvement review`.
