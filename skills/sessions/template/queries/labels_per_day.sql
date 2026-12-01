-- Label counts per day (counted prompts only), one label model. Unlabelled shows as NULL: run --label to fill.
SELECT p.day, l.label, COUNT(*) n
FROM prompts p LEFT JOIN labels l ON l.prompt_key = p.prompt_key AND l.model = 'gemma4:12b'
WHERE p.excluded_as IS NULL GROUP BY p.day, l.label ORDER BY p.day, n DESC;
