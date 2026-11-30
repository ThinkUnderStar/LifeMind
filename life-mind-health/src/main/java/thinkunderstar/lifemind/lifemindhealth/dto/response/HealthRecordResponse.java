package thinkunderstar.lifemind.lifemindhealth.dto.response;

import lombok.Data;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 身体状况记录响应。
 */
@Data
public class HealthRecordResponse {

    private Long id;

    private Long userId;

    private LocalDate recordDate;

    private String metric;

    private String metricName;

    private String value;

    private String unit;

    private String sourceQuote;

    private String note;

    private String source;

    private LocalDateTime createTime;
}
