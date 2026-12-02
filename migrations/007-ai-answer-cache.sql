CREATE TABLE IF NOT EXISTS ai_answer_cache (
  id BIGINT NOT NULL AUTO_INCREMENT,
  cache_key CHAR(64) NOT NULL,
  channel VARCHAR(16) NOT NULL,
  access_scope VARCHAR(32) NOT NULL,
  knowledge_domain VARCHAR(64) NOT NULL,
  normalized_question VARCHAR(512) NOT NULL,
  answer TEXT NOT NULL,
  citations JSON NOT NULL,
  source_metadata JSON NOT NULL,
  hit_count INT NOT NULL DEFAULT 0,
  last_hit_time DATETIME NULL,
  expire_time DATETIME NOT NULL,
  create_time DATETIME NOT NULL,
  update_time DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_ai_answer_cache_key (cache_key),
  KEY idx_ai_answer_cache_scope (channel, access_scope, knowledge_domain, expire_time),
  KEY idx_ai_answer_cache_last_hit (last_hit_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS ai_answer_cache_metric (
  id BIGINT NOT NULL AUTO_INCREMENT,
  metric_date DATE NOT NULL,
  channel VARCHAR(16) NOT NULL,
  access_scope VARCHAR(32) NOT NULL,
  knowledge_domain VARCHAR(64) NOT NULL,
  lookup_count INT NOT NULL DEFAULT 0,
  hit_count INT NOT NULL DEFAULT 0,
  miss_count INT NOT NULL DEFAULT 0,
  bypass_count INT NOT NULL DEFAULT 0,
  store_count INT NOT NULL DEFAULT 0,
  update_time DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_ai_answer_cache_metric_day (
    metric_date, channel, access_scope, knowledge_domain
  ),
  KEY idx_ai_answer_cache_metric_scope (channel, access_scope, metric_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
