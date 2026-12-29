-- Optional, read-only PostgreSQL summary for the WEBSITE database only.
-- Run with a restricted reporting role. Confirm deployment and schema first.
-- Counts signups, not unique companies, booked demos or install events.
SELECT (created_at AT TIME ZONE 'Asia/Kolkata')::date AS india_day,
       CASE WHEN source='home-demo' THEN 'demo request' ELSE 'other signup' END AS purpose_group,
       business_type, count(*) AS signups
FROM waitlist_signup
WHERE created_at >= (((now() AT TIME ZONE 'Asia/Kolkata')::date - 29)::timestamp AT TIME ZONE 'Asia/Kolkata')
  AND created_at <= now()
GROUP BY 1,2,3 ORDER BY 1 DESC,2,3;
