package thinkunderstar.lifemind.lifemindbill.module.subscription.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableLogic;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 模块② 订阅哨兵：一笔周期订阅。
 *
 * <p>哨兵只盯两件事，都由下面这几个字段直接决定，不做推断：
 * <ul>
 *     <li>周期扣款 — {@code nextChargeDate} + {@code cycle}，到期前一天提醒；</li>
 *     <li>试用到期 — {@code trialEndDate}，非空表示当前处于试用期，到期会扣费。</li>
 * </ul>
 * 到扣款日不会自动记账：由 SubscriptionChargeService 生成一条待确认账 + 一条站内通知，
 * 用户确认后才落成正式账单。
 */
@Data
@TableName("subscription")
public class Subscription {

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private Long userId;

    /** 订阅名称，如 Netflix / iCloud */
    private String name;

    /** 当前每期金额 */
    private BigDecimal amount;

    private String currency;

    /** 周期：weekly/monthly/quarterly/yearly */
    private String cycle;

    /** 下次扣款日 */
    private LocalDate nextChargeDate;

    /** 试用到期日，非空表示当前是试用期 */
    private LocalDate trialEndDate;

    private String category;

    /** 状态：active/cancelled/expired */
    private String status;

    /** 来源：manual/bill_detected */
    private String source;

    private String note;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;

    @TableLogic
    private Integer deleted;
}
