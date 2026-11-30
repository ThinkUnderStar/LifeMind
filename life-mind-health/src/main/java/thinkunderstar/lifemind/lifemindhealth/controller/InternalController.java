package thinkunderstar.lifemind.lifemindhealth.controller;

import jakarta.validation.Valid;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthNotifyRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordCreateRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.EmotionDiaryResponse;
import thinkunderstar.lifemind.lifemindhealth.dto.response.HealthRecordResponse;
import thinkunderstar.lifemind.lifemindhealth.service.core.EmotionDiaryService;
import thinkunderstar.lifemind.lifemindhealth.service.core.HealthNotificationService;
import thinkunderstar.lifemind.lifemindhealth.service.core.HealthRecordService;

import java.time.LocalDate;
import java.util.Map;

/**
 * agent 专用内部接口。
 *
 * <p>三个入口对应三条链路的写侧：
 * <ul>
 *     <li>{@code POST /internal/record}       —— 聊天里识别到身体状况，静默写入；</li>
 *     <li>{@code POST /internal/notify}       —— 发一条需要弹窗的健康提醒；</li>
 *     <li>{@code POST /internal/emotion/generate} —— 手动触发指定用户某天的日记生成（调试/补算用）。</li>
 * </ul>
 *
 * <p>鉴权走共享密钥 {@code X-Internal-Token}（见 {@code InternalTokenFilter}），
 * 不依赖网关注入的身份头，因此 userId 必须由调用方在请求体里显式给出。
 * 这些接口一律不进网关路由（gateway.yaml 里不放 /life-mind/health/internal/**），
 * 只允许 agent 内网直连。
 */
@RestController
@RequestMapping("/internal")
public class InternalController {

    private final HealthRecordService recordService;

    private final HealthNotificationService notificationService;

    private final EmotionDiaryService diaryService;

    public InternalController(HealthRecordService recordService,
                              HealthNotificationService notificationService,
                              EmotionDiaryService diaryService) {
        this.recordService = recordService;
        this.notificationService = notificationService;
        this.diaryService = diaryService;
    }

    /**
     * 聊天里识别到身体状况指标，静默落一条记录。
     */
    @PostMapping("/record")
    public Result<HealthRecordResponse> record(@Valid @RequestBody HealthRecordCreateRequest request) {
        return recordService.create(request);
    }

    /**
     * 投递一条需要弹窗的健康提醒。
     */
    @PostMapping("/notify")
    public Result<Void> notify(@Valid @RequestBody HealthNotifyRequest request) {
        return notificationService.notify(request);
    }

    /**
     * 手动触发生成指定用户某天的情绪日记。
     *
     * <p>正常情况由定时任务自动跑，这个接口只用于调试和补算历史。
     * 当天不该写日记（强度不足）时 data 为 null。
     */
    @PostMapping("/emotion/generate")
    public Result<EmotionDiaryResponse> generateEmotion(
            @RequestParam("userId") Long userId,
            @RequestParam(value = "date", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date) {
        EmotionDiaryResponse diary = diaryService.generateForUser(
                userId, date == null ? LocalDate.now() : date);
        return Result.success(diary);
    }

    /**
     * 内部健康检查：不写库、不调 agent，确认进程活着。
     */
    @GetMapping("/ping")
    public Result<Map<String, Object>> ping() {
        return Result.success(Map.of("service", "life-mind-health", "ok", true));
    }
}
