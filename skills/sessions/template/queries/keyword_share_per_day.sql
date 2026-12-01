-- Per day: sessions whose typed prompts hit the words >= 3 times, their cost vs the day's total. Edit the words.
WITH d AS (SELECT session, msg_id, MAX(day) day, MAX(input) i, MAX(output) o, MAX(cw_5m) cw5, MAX(cw_1h) cw1, MAX(cw) cw, MAX(cr) cr
           FROM usage_rows GROUP BY msg_id),
cost AS (SELECT session, MIN(day) day, SUM(i + 1.25*cw5 + 2.0*cw1 + 1.25*(cw-cw5-cw1) + 0.1*cr + 5*o)/1e6 wM FROM d GROUP BY session),
hits AS (SELECT session, SUM(lower(text) LIKE '%login%' OR lower(text) LIKE '%auth%') n
         FROM prompts WHERE excluded_as IS NULL GROUP BY session),
day AS (SELECT day, SUM(wM) all_wM FROM cost GROUP BY day)
SELECT c.day, COUNT(*) sessions, ROUND(SUM(c.wM),1) topic_wM, ROUND(day.all_wM,1) day_wM,
       ROUND(100.0*SUM(c.wM)/day.all_wM) pct
FROM cost c JOIN hits h USING(session) JOIN day USING(day) WHERE h.n >= 3 GROUP BY c.day ORDER BY c.day;
