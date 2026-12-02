CREATE TABLE IF NOT EXISTS ai_action_execution (
  id BIGINT NOT NULL AUTO_INCREMENT,
  idempotency_key CHAR(64) NOT NULL,
  actor_user_id BIGINT NOT NULL,
  chat_session_id VARCHAR(64) NULL,
  action VARCHAR(64) NOT NULL,
  result_json JSON NOT NULL,
  create_time DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_ai_action_idempotency (idempotency_key),
  KEY idx_ai_action_actor_time (actor_user_id, create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
