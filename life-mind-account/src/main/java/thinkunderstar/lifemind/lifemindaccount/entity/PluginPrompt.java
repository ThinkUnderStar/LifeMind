package thinkunderstar.lifemind.lifemindaccount.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/**
 * 插件能力描述表：写给模型看的那份「这个插件能办什么」。
 *
 * <p>与 {@link Plugin} 的分工：{@code plugin} 是市场目录（上下架、默认启用、图标、版本），
 * 这张表是说明书。同一件事不写两处——展示名仍取 {@code plugin.name}，
 * 这里只存提示词要用的概述与能力清单。
 *
 * <p>为什么允许「有插件、没这一行」：工具还没做完的插件不该给模型任何承诺。
 * 缺行 = 不出现 = 模型不会说「我可以帮你记体重」。
 */
@Data
@TableName("plugin_prompt")
public class PluginPrompt {

    /**
     * 主键
     */
    @TableId(type = IdType.AUTO)
    private Long id;

    /**
     * 插件标识：与 {@code plugin.plugin_key}、agent 工具名前缀三者一致
     */
    private String pluginKey;

    /**
     * 一句话能力概述，拼进提示词首行
     */
    private String summary;

    /**
     * 能力清单：一行一条，渲染时按行拆成列表项。
     *
     * <p>存纯文本而不是 JSON 数组，是因为改文案的人不需要懂结构；
     * 解析方按换行切分即可，也不需要一个容错的 JSON 反序列化器。
     */
    private String capabilities;

    /**
     * 是否启用到提示词：0-停用 1-启用。停用不影响插件本身能否使用。
     */
    private Integer status;

    /**
     * 排序，越小越靠前
     */
    private Integer sort;

    /**
     * 创建时间
     */
    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    /**
     * 更新时间
     */
    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;
}
