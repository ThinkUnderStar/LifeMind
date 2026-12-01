package thinkunderstar.lifemind.lifemindaccount.dto.response;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 插件能力描述（内部接口返回，给 agent 组装提示词）。
 *
 * <p>只带提示词用得上的四样：标识、展示名、一句话概述、能力清单。
 * 不含 icon / version / enabled —— 模型不需要，带上只是把市场字段泄进上下文。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class PluginPromptResponse {

    /**
     * 插件标识：与 agent 的工具名前缀一致，agent 据此与用户启用的插件集合对齐
     */
    private String pluginKey;

    /**
     * 展示名，取自 plugin.name
     */
    private String name;

    /**
     * 一句话能力概述
     */
    private String summary;

    /**
     * 能力清单原文（一行一条，未拆分成数组）。
     *
     * <p>这里保持原文：拆分是渲染方的事，agent 侧要按提示词的排版决定怎么切，
     * 服务端先拆一遍等于把排版规则固化在 Java 里。
     */
    private String capabilities;
}
