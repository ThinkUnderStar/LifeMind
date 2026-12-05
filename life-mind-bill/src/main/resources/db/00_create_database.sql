-- 账单服务独立库：账单、待确认账单、订阅哨兵数据是本服务私有数据，
-- 不与 account / message / schedule / health 共库。
CREATE DATABASE IF NOT EXISTS `life_mind_bill`
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE `life_mind_bill`;
