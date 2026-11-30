-- 健康插件服务独立库：身体状况、情绪日记是本服务私有数据，
-- 不与 account / message / schedule 共库。
CREATE DATABASE IF NOT EXISTS `life_mind_health`
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE `life_mind_health`;
