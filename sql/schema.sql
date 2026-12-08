CREATE DATABASE IF NOT EXISTS research CHARACTER SET utf8mb4;
USE research;

CREATE TABLE IF NOT EXISTS monthly_sales (
    period CHAR(7) NOT NULL,
    segment VARCHAR(48) NOT NULL,
    units INT UNSIGNED NOT NULL,
    scope VARCHAR(96) NOT NULL,
    PRIMARY KEY (period, segment)
);

INSERT IGNORE INTO monthly_sales (period, segment, units, scope) VALUES
    ('2025-10', '纯电动', 1800, '演示数据，国内零售'),
    ('2025-10', '插电混动', 1200, '演示数据，国内零售'),
    ('2026-09', '纯电动', 2200, '演示数据，国内零售'),
    ('2026-09', '插电混动', 1440, '演示数据，国内零售'),
    ('2026-10', '纯电动', 2400, '演示数据，国内零售'),
    ('2026-10', '插电混动', 1500, '演示数据，国内零售');
