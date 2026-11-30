package thinkunderstar.lifemind.lifemindhealth.dto.response;

import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.Data;

import java.util.List;

/**
 * agent 内部情绪生成接口的返回体。
 *
 * <p>字段与 agent 侧 {@code EmotionDiaryDto} 逐字对齐（snake_case），
 * 通过 {@code @JsonProperty} 映射，反序列化后由 service 决定要不要落库。
 */
@Data
public class EmotionGenerateResult {

    @JsonProperty("user_id")
    private Long userId;

    @JsonProperty("record_date")
    private String recordDate;

    private String mood;

    /**
     * 情绪强度 0-3
     */
    private Integer intensity;

    /**
     * 心情打分 1-5
     */
    private Integer score;

    private List<String> tags;

    /**
     * 是否值得写日记：强度不足时为 false，此时 title/content 为 null
     */
    @JsonProperty("should_write")
    private Boolean shouldWrite;

    private String title;

    private String content;

    @JsonProperty("source_quote")
    private String sourceQuote;

    @JsonProperty("message_count")
    private Integer messageCount;

    /**
     * true-模型输出解析失败，已降级为这一天没情绪
     */
    private Boolean degraded;
}
