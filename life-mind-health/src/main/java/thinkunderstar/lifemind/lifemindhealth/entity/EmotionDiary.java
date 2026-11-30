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
 * 情绪日记表。
 *
 * <p>生成链路与身体状况不同：不由聊天直接写入，而是由本服务的定时任务在每天固定时刻
 * 调用 agent 的内部生成接口（{@code /v1/internal/emotion-diary/generate}），
 * agent 读当天会话里的用户消息、产出一份 JSON，本服务解析后存库。
 *
 * <p>一个用户一天一篇：{@code (user_id, record_date)} 上有唯一索引，
 * 定时任务重跑时走 update 而不是再插一行。
 */
@Data
@TableName("emotion_diary")
public class EmotionDiary {

    @TableId(type = IdType.AUTO)
    private Long id;

    /**
     * 归属用户ID
     */
    private Long userId;

    /**
     * 日记归属日期
     */
    private LocalDate recordDate;

    /**
     * 情绪主类：平静 / 开心 / 焦虑 / 低落 / 疲惫 / 愤怒 等
     */
    private String mood;

    /**
     * 情绪强度：0-3，0 表示这一天没有明显情绪（与 agent 生成接口的口径一致）
     */
    private Integer intensity;

    /**
     * 心情打分：1-5，模型没给时为 null
     */
    private Integer score;

    /**
     * 情绪标签，逗号分隔
     */
    private String tags;

    /**
     * 日记标题
     */
    private String title;

    /**
     * 日记正文
     */
    private String content;

    /**
     * 引用的一句话：agent 从当天原话里挑出的最能代表情绪的一句
     */
    private String sourceQuote;

    /**
     * 参与生成的消息条数：0 表示当天没有有效对话，这篇是降级产物
     */
    private Integer messageCount;

    /**
     * 是否降级生成：true 表示模型输出解析失败，用了平静兜底
     */
    private Integer degraded;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;

    @TableLogic
    private Integer deleted;
}
