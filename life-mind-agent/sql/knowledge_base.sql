-- 会话知识库：建表脚本（MySQL 8，库：agent 自己的库，与 conversation / chat_message 同库）
--
-- 设计口径：
--   1. 一个会话最多一个知识库，首个文件上传时懒创建（没有 kb 行 = 还没传过文件）；
--   2. 不往 conversation 表加 kb_id：库是资料、会话是对话，生命周期不该绑死；
--   3. Milvus 集合名由 knowledge_base.id 派生（life_mind_kb_{id}），不落库、可重算；
--   4. 两张表都软删，与 conversation / chat_message 的口径一致。
--
-- 执行前先确认当前库：SELECT DATABASE();

CREATE TABLE IF NOT EXISTS `knowledge_base` (
  `id`              BIGINT       NOT NULL AUTO_INCREMENT COMMENT '知识库ID；Milvus 集合名 life_mind_kb_{id}',
  `user_id`         BIGINT       NOT NULL COMMENT '归属用户ID',
  `conversation_id` BIGINT       NOT NULL COMMENT '归属会话ID；一个会话一个库',
  `title`           VARCHAR(255) NOT NULL DEFAULT '' COMMENT '知识库名称，默认取会话标题',
  `document_count`  INT          NOT NULL DEFAULT 0 COMMENT '已成功入库的文件数（冗余，展示用）',
  `create_time`     DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time`     DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `deleted`         TINYINT      NOT NULL DEFAULT 0 COMMENT '0-正常 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_kb_user` (`user_id`),
  KEY `idx_kb_conversation` (`conversation_id`, `deleted`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='会话知识库';

CREATE TABLE IF NOT EXISTS `kb_document` (
  `id`          BIGINT       NOT NULL AUTO_INCREMENT COMMENT '文件ID；也是 Milvus 里的 document_id',
  `kb_id`       BIGINT       NOT NULL COMMENT '所属知识库ID',
  `user_id`     BIGINT       NOT NULL COMMENT '归属用户ID，删除时直接校验',
  `file_name`   VARCHAR(255) NOT NULL COMMENT '原始文件名',
  `file_path`   VARCHAR(500) NOT NULL COMMENT '落盘相对路径（相对 KB_DOCUMENT_ROOT）',
  `file_size`   BIGINT       NOT NULL DEFAULT 0 COMMENT '文件字节数',
  `file_ext`    VARCHAR(16)  NOT NULL DEFAULT '' COMMENT 'pdf / docx / txt / md',
  `chunk_count` INT          NOT NULL DEFAULT 0 COMMENT '成功写入 Milvus 的块数',
  `status`      TINYINT      NOT NULL DEFAULT 1 COMMENT '0-处理中 1-可用 2-失败',
  `error_msg`   VARCHAR(500) DEFAULT NULL COMMENT '失败原因，直接展示给用户',
  `create_time` DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `deleted`     TINYINT      NOT NULL DEFAULT 0 COMMENT '0-未删 1-已删',
  PRIMARY KEY (`id`),
  KEY `idx_kbdoc_kb` (`kb_id`, `deleted`),
  KEY `idx_kbdoc_user` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='知识库文件';
