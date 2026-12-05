package thinkunderstar.lifemind.lifemindbill.module.notification.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 后台通知：余额不足预警记录。
 *
 * <p>定时任务按现金流预演算出未来会跌破安全线的日子，逐日落一条。
 * (user_id, event_key) 唯一，event_key = 日期 + 级别——同一天同一级别只提醒一次，
 * 用户改账导致预演变化时旧预警不会重复轰炸。
 */
@Data
@TableName("balance_warning_log")
public class BalanceWarningLog {

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private Long userId;

    /** 预计跌破安全线的日期 */
    private LocalDate warningDate;

    /** 该日预计余额 */
    private BigDecimal balance;

    /** 安全线阈值 */
    private BigDecimal safetyLine;

    /** 级别：1 预警（低于安全线） 2 严重（余额为负） */
    private Integer level;

    private String message;

    /** 是否已投递通知：0未投 1已投 */
    private Integer notified;

    /** 去重键：日期 + 级别 */
    private String eventKey;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;
}
