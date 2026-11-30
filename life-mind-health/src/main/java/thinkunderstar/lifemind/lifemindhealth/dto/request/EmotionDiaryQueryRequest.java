package thinkunderstar.lifemind.lifemindhealth.dto.request;

import lombok.Data;

import java.time.LocalDate;

/**
 * 情绪日记查询入参。
 */
@Data
public class EmotionDiaryQueryRequest {

    /**
     * 起始日期，可空
     */
    private LocalDate startDate;

    /**
     * 结束日期，可空
     */
    private LocalDate endDate;

    /**
     * 单页条数，服务端收口上限
     */
    private Integer size = 30;
}
