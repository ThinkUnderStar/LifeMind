-- conversation 表增加「上一轮估算的上下文 token 数」。
-- 写入方：agent 图末端 compress_conversation，每轮结束按 count_tokens_approximately 回写。
-- 读取方：/v1/session/list → ConversationDto.context_tokens → 前端按 8000（压缩点 4000 × 2）显示占用。
-- 本机 MySQL 不支持 ADD COLUMN IF NOT EXISTS；执行前先 SHOW COLUMNS 判断，
-- 字段已存在时跳过本脚本即可。
ALTER TABLE `conversation`
  ADD COLUMN `context_tokens` int NOT NULL DEFAULT 0
  COMMENT '上一轮主对话上下文估算 token 数；展示用，越接近 8000 越该压缩' AFTER `update_time`;
