-- Cost per session (dedup by msg_id, wM_tier pricing). Edit the session-id prefixes in the WHERE line, or drop it for all.
WITH d AS (SELECT session, msg_id, MAX(day) day, MIN(clock) clock, MAX(input) i, MAX(output) o, MAX(cw_5m) cw5, MAX(cw_1h) cw1,
                  MAX(cw) cw, MAX(cr) cr FROM usage_rows GROUP BY msg_id),
u AS (SELECT session, MIN(day) day, MIN(clock) t0, MAX(clock) t1, COUNT(*) turns,
             SUM(i + 1.25*cw5 + 2.0*cw1 + 1.25*(cw-cw5-cw1) + 0.1*cr + 5*o)/1e6 wM FROM d GROUP BY session),
p AS (SELECT session, COUNT(*) prompts FROM prompts WHERE excluded_as IS NULL GROUP BY session),
t AS (SELECT session, COUNT(*) tools FROM tool_calls GROUP BY session)
SELECT u.day, substr(session,1,8) s, t0, t1, ROUND(wM,1) wM, turns, prompts, tools
FROM u LEFT JOIN p USING(session) LEFT JOIN t USING(session)
WHERE substr(session,1,8) IN ('aaaaaaaa','bbbbbbbb')
ORDER BY u.day, t0;
