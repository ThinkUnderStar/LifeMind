USE `life_mind_bill`;

-- 正式账单：一行一笔。
-- 金额用正数存储，方向由 direction 表达；错账不直接改历史，走红冲（reversal_of 指向原账）。
-- 金额/方向/账单日期的 1 天锁定窗口在 Service 层按 create_time 计算，库层不设触发器。
CREATE TABLE IF NOT EXISTS `bill` (
    `id`           BIGINT          NOT NULL AUTO_INCREMENT COMMENT '主键',
    `user_id`      BIGINT          NOT NULL COMMENT '归属用户ID',
    `direction`    VARCHAR(16)     NOT NULL COMMENT '方向：expense-出账 income-入账',
    `amount`       DECIMAL(14, 2)  NOT NULL COMMENT '金额（正数）',
    `bill_date`    DATE            NOT NULL COMMENT '账单归属日期',
    `purpose`      VARCHAR(128)            DEFAULT NULL COMMENT '用途：非必填，允许后补',
    `note`         VARCHAR(512)            DEFAULT NULL COMMENT '备注/标签',
    `source`       VARCHAR(32)     NOT NULL DEFAULT 'web' COMMENT '来源：web/agent/subscription_sentinel/reversal',
    `reversal_of`  BIGINT                   DEFAULT NULL COMMENT '红冲指向的原账单ID',
    `create_time`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间（锁定窗口起点）',
    `update_time`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `deleted`      TINYINT         NOT NULL DEFAULT 0 COMMENT '逻辑删除：0-否 1-是',
    PRIMARY KEY (`id`),
    KEY `idx_user_date` (`user_id`, `bill_date`),
    KEY `idx_user_create` (`user_id`, `create_time`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COMMENT = '正式账单表';
