package thinkunderstar.lifemind.lifemindhealth.task;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import thinkunderstar.lifemind.lifemindhealth.service.core.EmotionDiaryService;

import java.time.LocalDate;
import java.util.List;

/**
 * 情绪日记定时生成任务。
 *
 * <p>每天固定时刻跑一次，为当天有健康记录、但还没生成日记的用户补算。
 * 用 {@code cron} 而不是固定间隔：日记是「一天一篇」的按天产物，跟开机多久无关。
 *
 * <p>异常必须自己吞掉：{@code @Scheduled} 方法抛异常会打进调度器日志，
 * 掩盖「到底是 agent 连不上还是数据库挂了」这类关键信息。
 *
 * <p>多实例部署说明：每个实例都会跑，但 service 层按 {@code (user_id, record_date)}
 * 先查再写 + 数据库唯一索引兜底，重复跑不会插出第二篇；代价是多实例会重复调几次 agent。
 * 单实例部署（当前）无需关心。
 */
@Slf4j
@Component
public class EmotionDiaryTask {

    private final EmotionDiaryService diaryService;

    @Value("${life-mind.health.emotion.enabled:true}")
    private boolean emotionEnabled;

    public EmotionDiaryTask(EmotionDiaryService diaryService) {
        this.diaryService = diaryService;
    }

    /**
     * 每天 22:00 生成当天的情绪日记。
     *
     * <p>cron 与开关都在 Nacos 的 health.yaml 里（cron 通过 @Scheduled 常量写死在这里，
     * 开关用 @Value 注入）。改时间需要改代码重启，改开关不需要。
     */
    @Scheduled(cron = "0 0 22 * * ?", zone = "Asia/Shanghai")
    public void generateDailyDiaries() {
        if (!emotionEnabled) {
            log.info("情绪日记定时生成已关闭，跳过本轮");
            return;
        }
        try {
            LocalDate today = LocalDate.now();
            List<Long> generated = diaryService.generateForActiveUsers(today);
            if (!generated.isEmpty()) {
                log.info("情绪日记生成完成，本次处理 {} 个用户", generated.size());
            }
        } catch (Exception e) {
            log.error("情绪日记定时任务失败，等待明天重试", e);
        }
    }
}
