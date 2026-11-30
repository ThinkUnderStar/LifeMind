package thinkunderstar.lifemind.lifemindhealth.service.core;

import com.baomidou.mybatisplus.core.metadata.IPage;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.EmotionDiaryQueryRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.EmotionDiaryResponse;

import java.time.LocalDate;
import java.util.List;

/**
 * 情绪日记服务。
 */
public interface EmotionDiaryService {

    /**
     * 为指定用户生成并保存某一天的情绪日记。
     *
     * <p>调 agent 内部接口拿 JSON，should_write=true 才落正文；
     * 同一天重跑走更新（按 user_id + record_date 定位）。
     *
     * @return 保存后的日记；当天没有值得写的内容时返回 null
     */
    EmotionDiaryResponse generateForUser(Long userId, LocalDate date);

    /**
     * 定时任务入口：为当天有健康记录、但还没生成日记的用户批量生成。
     *
     * @return 本次成功生成的用户ID列表
     */
    List<Long> generateForActiveUsers(LocalDate date);

    /**
     * 当前用户分页查询自己的日记。
     */
    Result<IPage<EmotionDiaryResponse>> page(EmotionDiaryQueryRequest queryRequest);

    /**
     * 按日期取当前用户当天的日记，可空。
     */
    Result<EmotionDiaryResponse> getByDate(LocalDate date);
}
