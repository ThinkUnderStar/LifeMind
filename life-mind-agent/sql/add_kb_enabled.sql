-- 会话知识库：关联开关（默认 1-关联，老会话行为不变）
-- MySQL 8 的 ADD COLUMN IF NOT EXISTS 在本机版本上不稳定，执行前先查列再 ALTER（幂等）。
-- 关掉关联后文件不动，只是不进提示词、不参与检索；随时可以再打开。

ALTER TABLE `knowledge_base`
  ADD COLUMN `enabled` TINYINT NOT NULL DEFAULT 1
  COMMENT '1-关联到本会话，参与对话检索；0-不关联，文件保留但不生效' AFTER `document_count`;
