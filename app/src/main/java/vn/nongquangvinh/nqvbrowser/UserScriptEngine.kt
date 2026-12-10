package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.webkit.WebView
import android.util.Log

/**
 * Small, permission-free userscript runtime for Android WebView.
 * This is intentionally not a Chrome extension/CRX loader.
 */
object UserScriptEngine {
    data class Tool(
        val id: String,
        val name: String,
        val description: String,
        val javascript: String
    )

    private const val PREFS = "nqv_userscripts"
    private const val KEY_INSTALLED = "installed_ids"

    val catalog: List<Tool> = listOf(
        Tool(
            id = "reader-clean",
            name = "Chế độ đọc gọn",
            description = "Làm nội dung bài viết dễ đọc hơn, giới hạn chiều rộng và tăng khoảng cách dòng.",
            javascript = """(function(){try{var s=document.getElementById('nqv-us-reader');if(!s){s=document.createElement('style');s.id='nqv-us-reader';s.textContent='article,main,[role=main]{max-width:860px!important;margin-left:auto!important;margin-right:auto!important;line-height:1.8!important;font-size:1.04em!important}';(document.head||document.documentElement).appendChild(s);}document.documentElement.dataset.nqvReaderMode='on';console.log('NQV_USERSCRIPT_EXECUTED|reader-clean');return 'NQV_USERSCRIPT_EXECUTED|reader-clean';}catch(e){return 'NQV_USERSCRIPT_ERROR|reader-clean';}})();"""
        ),
        Tool(
            id = "night-view",
            name = "Giao diện đọc ban đêm",
            description = "Giảm độ sáng nền trang; đảo màu có hoàn nguyên cho ảnh và video.",
            javascript = """(function(){try{var s=document.getElementById('nqv-us-night');if(!s){s=document.createElement('style');s.id='nqv-us-night';s.textContent='html{filter:invert(.88) hue-rotate(180deg)!important;background:#111!important}img,video,picture,canvas,svg{filter:invert(1) hue-rotate(180deg)!important}';(document.head||document.documentElement).appendChild(s);}document.documentElement.dataset.nqvNightView='on';console.log('NQV_USERSCRIPT_EXECUTED|night-view');return 'NQV_USERSCRIPT_EXECUTED|night-view';}catch(e){return 'NQV_USERSCRIPT_ERROR|night-view';}})();"""
        ),
        Tool(
            id = "reduce-motion",
            name = "Giảm chuyển động",
            description = "Giảm animation và hiệu ứng chuyển cảnh trên trang web.",
            javascript = """(function(){try{var s=document.getElementById('nqv-us-motion');if(!s){s=document.createElement('style');s.id='nqv-us-motion';s.textContent='*,*::before,*::after{scroll-behavior:auto!important;animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}';(document.head||document.documentElement).appendChild(s);}document.documentElement.dataset.nqvReducedMotion='on';console.log('NQV_USERSCRIPT_EXECUTED|reduce-motion');return 'NQV_USERSCRIPT_EXECUTED|reduce-motion';}catch(e){return 'NQV_USERSCRIPT_ERROR|reduce-motion';}})();"""
        )
    )

    fun installedIds(context: Context): Set<String> {
        val saved = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getStringSet(KEY_INSTALLED, emptySet()).orEmpty()
        return saved.toSet()
    }

    fun setInstalled(context: Context, id: String, enabled: Boolean): Boolean {
        if (catalog.none { it.id == id }) return false
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val installed = prefs.getStringSet(KEY_INSTALLED, emptySet()).orEmpty().toMutableSet()
        if (enabled) installed.add(id) else installed.remove(id)
        return prefs.edit().putStringSet(KEY_INSTALLED, installed).commit()
    }

    fun injectEnabledScripts(webView: WebView, pageUrl: String, context: Context) {
        if (!(pageUrl.startsWith("https://", true) || pageUrl.startsWith("http://", true))) return
        val enabled = installedIds(context)
        // Remove styles from tools that were uninstalled while this document was open.
        catalog.filter { it.id !in enabled }.forEach { tool ->
            val styleId = when (tool.id) {
                "reader-clean" -> "nqv-us-reader"
                "night-view" -> "nqv-us-night"
                "reduce-motion" -> "nqv-us-motion"
                else -> return@forEach
            }
            val cleanup = "(function(){var s=document.getElementById('$styleId');if(s)s.remove();})()"
            webView.evaluateJavascript(cleanup, null)
        }
        catalog.filter { it.id in enabled }.forEach { tool ->
            webView.evaluateJavascript(tool.javascript) { result ->
                Log.i("NQV-Userscript", "RUN_RESULT id=${tool.id} result=${result ?: "null"} url=${pageUrl.take(180)}")
            }
        }
    }
}
