-- Share of 'steer' prompts in keyword sessions vs the rest, one label model. Edit the words and the model.
WITH hits AS (SELECT session, SUM(lower(text) LIKE '%login%' OR lower(text) LIKE '%auth%') n
              FROM prompts WHERE excluded_as IS NULL GROUP BY session)
SELECT CASE WHEN h.n >= 3 THEN 'keyword sessions' ELSE 'other sessions' END grp, COUNT(*) labelled,
       SUM(l.label='steer') steer, ROUND(100.0*SUM(l.label='steer')/COUNT(*)) steer_pct
FROM prompts p JOIN labels l USING(prompt_key) JOIN hits h USING(session)
WHERE p.excluded_as IS NULL AND l.model = 'gemma4:12b' GROUP BY grp;
