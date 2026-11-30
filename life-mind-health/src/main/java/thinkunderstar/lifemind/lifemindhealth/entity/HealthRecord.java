package thinkunderstar.lifemind.lifemindhealth.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableLogic;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 身体状况记录表。
 *
 * <p>来源不是表单录入，而是 agent 在聊天里识别到用户提到体重、血压、睡眠等数据后静默写入：
 * 用户不需要专门打开健康页面填写，说过的话自动成为一条可回看的记录。
 *
 * <p>一行一条指标：同一个用户在同一个时间点提到多个指标（体重 + 体脂）就写多行，
 * 靠 {@code metric} 区分。这样后续做单项趋势图时不用拆 JSON 字段。
 */
@Data
@TableName("health_record")
public class HealthRecord {

    @TableId(type = IdType.AUTO)
    private Long id;

    /**
     * 归属用户ID
     */
    private Long userId;

    /**
     * 记录日期：指标归属哪一天，可能早于写入时间（用户补记前天体重）
     */
    private LocalDate recordDate;

    /**
     * 指标名：weight-体重 blood_pressure-血压 heart_rate-心率 sleep-睡眠 blood_sugar-血糖 step-步数
     */
    private String metric;

    /**
     * 指标展示名：体重 / 血压 / 睡眠时长，前端直接显示，省去字典映射
     */
    private String metricName;

    /**
     * 指标值：数值或文本（血压是 "120/80"，睡眠是 "7.5"），统一用字符串承载
     */
    private String value;

    /**
     * 单位：kg / mmHg / bpm / h / mmol/L / 步
     */
    private String unit;

    /**
     * 用户原话：这条指标是从哪句话里抽出来的，便于回溯核对
     */
    private String sourceQuote;

    /**
     * 备注：agent 可选的补充说明
     */
    private String note;

    /**
     * 数据来源：web-用户手填 agent-聊天静默记录
     */
    private String source;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;

    @TableLogic
    private Integer deleted;
}
