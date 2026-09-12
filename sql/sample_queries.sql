USE subscription_management;

-- CRUD: Create
INSERT INTO subscriptions
(user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
VALUES (1, 1, 'Disney+ Hotstar', 299.00, '2026-06-15', 'Active', 'Sports plan');

-- CRUD: Read with JOIN and ORDER BY
SELECT
    s.service_name,
    c.category_name,
    s.monthly_cost,
    s.renewal_date,
    s.payment_status
FROM subscriptions s
JOIN categories c ON s.category_id = c.category_id
WHERE s.user_id = 1
ORDER BY s.renewal_date ASC;

-- CRUD: Update
UPDATE subscriptions
SET monthly_cost = 699.00, payment_status = 'Active'
WHERE subscription_id = 1;

-- CRUD: Delete
DELETE FROM subscriptions
WHERE subscription_id = 11;

-- GROUP BY with aggregate function
SELECT
    c.category_name,
    COUNT(s.subscription_id) AS subscription_count,
    SUM(s.monthly_cost) AS total_monthly_cost
FROM categories c
LEFT JOIN subscriptions s ON c.category_id = s.category_id
GROUP BY c.category_id, c.category_name
ORDER BY total_monthly_cost DESC;

-- Upcoming renewal reminder query
SELECT *
FROM view_upcoming_renewals
ORDER BY renewal_date ASC;

-- Monthly spending view
SELECT *
FROM view_user_monthly_spending
ORDER BY monthly_spending DESC;
