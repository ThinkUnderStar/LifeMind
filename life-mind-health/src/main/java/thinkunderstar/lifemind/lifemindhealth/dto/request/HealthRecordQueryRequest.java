package thinkunderstar.lifemind.lifemindhealth.dto.request;

import lombok.Data;

import java.time.LocalDate;

/**
 * 身体状况记录查询入参。
 */
@Data
public class HealthRecordQueryRequest {

    /**
     * 按指标过滤，可空：weight / blood_pressure / ...
     */
    private String metric;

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
    private Integer size = 50;
}
