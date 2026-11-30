package thinkunderstar.lifemind.lifemindhealth.dto.response;

import lombok.Data;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 情绪日记响应。
 */
@Data
public class EmotionDiaryResponse {

    private Long id;

    private Long userId;

    private LocalDate recordDate;

    /**
     * 主导情绪
     */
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

    private String title;

    private String content;

    private String sourceQuote;

    private Integer messageCount;

    /**
     * 是否降级生成
     */
    private Boolean degraded;

    private LocalDateTime createTime;
}
