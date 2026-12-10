package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.net.Uri
import android.util.Log
import android.os.Handler
import android.os.Looper
import android.webkit.WebView
import org.json.JSONArray
import org.json.JSONObject
import java.net.URL
import java.util.concurrent.Executors
import javax.net.ssl.HttpsURLConnection

/**
 * Small, explicit userscript runtime for Android WebView.
 *
 * This is not a Chrome extension host: WebView does not load Chrome Web Store
 * extension packages or the chrome.* extension API. Scripts are scoped by
 * their userscript @match metadata and run after the page finishes loading.
 */
object UserScriptStore {
    data class Item(
        val id: String,
        val name: String,
        val match: String,
        val source: String,
        val enabled: Boolean,
        val builtIn: Boolean
    )

    private const val PREFS = "nqv_browser"
    private const val KEY = "userscripts_v1"
    private const val MAX_SCRIPT_BYTES = 256 * 1024
    private val executor = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())

    private val readerScript = """
        (function(){
          if (window.__nqvReaderToolInstalled) return;
          window.__nqvReaderToolInstalled = true;
          var button = document.createElement('button');
          button.type = 'button';
          button.textContent = 'Aa';
          button.setAttribute('aria-label', 'Bật hoặc tắt chế độ đọc NQV');
          button.style.cssText = 'position:fixed;right:14px;bottom:18px;z-index:2147483646;border:1px solid rgba(255,255,255,.9);border-radius:24px;padding:10px 14px;background:rgba(245,250,247,.94);color:#163d2c;font:600 15px sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.2)';
          var active = false;
          button.addEventListener('click', function(){
            active = !active;
            document.documentElement.style.setProperty('--nqv-reader-font', active ? '20px' : '');
            document.documentElement.style.setProperty('--nqv-reader-line', active ? '1.75' : '');
            var style = document.getElementById('nqv-reader-style');
            if (!style) { style = document.createElement('style'); style.id = 'nqv-reader-style'; document.documentElement.appendChild(style); }
            style.textContent = active ? 'body{font-size:var(--nqv-reader-font)!important;line-height:var(--nqv-reader-line)!important} p,li{line-height:1.75!important}' : '';
            button.textContent = active ? 'Aa ✓' : 'Aa';
          });
          (document.body || document.documentElement).appendChild(button);
        })();
    """.trimIndent()

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun ensureBuiltIn(context: Context) {
        synchronized(this) {
            val p = prefs(context)
            if (p.contains(KEY)) return
            val arr = JSONArray()
            arr.put(JSONObject()
                .put("id", "nqv-reader-mode")
                .put("name", "NQV Chế độ đọc")
                .put("match", "*://*/*")
                .put("source", readerScript)
                .put("enabled", false)
                .put("builtIn", true))
            p.edit().putString(KEY, arr.toString()).apply()
        }
    }

    fun all(context: Context): List<Item> {
        ensureBuiltIn(context)
        val raw = prefs(context).getString(KEY, "[]").orEmpty()
        val array = runCatching { JSONArray(raw) }.getOrElse { JSONArray() }
        return (0 until array.length()).mapNotNull { index ->
            val item = array.optJSONObject(index) ?: return@mapNotNull null
            Item(
                id = item.optString("id"),
                name = item.optString("name", "Userscript"),
                match = item.optString("match"),
                source = item.optString("source"),
                enabled = item.optBoolean("enabled", false),
                builtIn = item.optBoolean("builtIn", false)
            )
        }
    }

    private fun write(context: Context, items: List<Item>) {
        val array = JSONArray()
        items.forEach { item ->
            array.put(JSONObject()
                .put("id", item.id)
                .put("name", item.name)
                .put("match", item.match)
                .put("source", item.source)
                .put("enabled", item.enabled)
                .put("builtIn", item.builtIn))
        }
        prefs(context).edit().putString(KEY, array.toString()).apply()
    }

    fun setEnabled(context: Context, id: String, enabled: Boolean) {
        write(context, all(context).map { if (it.id == id) it.copy(enabled = enabled) else it })
    }

    fun remove(context: Context, id: String) {
        write(context, all(context).filterNot { it.id == id || (it.builtIn && id == it.id) })
    }

    fun installFromUrl(context: Context, urlText: String, callback: (String) -> Unit) {
        executor.execute {
            val result = runCatching {
                val uri = Uri.parse(urlText.trim())
                require(uri.scheme.equals("https", true) && !uri.host.isNullOrBlank()) {
                    "Chỉ chấp nhận URL HTTPS hợp lệ."
                }
                val connection = URL(urlText.trim()).openConnection() as HttpsURLConnection
                connection.connectTimeout = 10000
                connection.readTimeout = 15000
                connection.instanceFollowRedirects = true
                connection.setRequestProperty("User-Agent", "NQV-Browser/2.0.1 UserscriptStore")
                connection.connect()
                require(connection.url.protocol.equals("https", true)) {
                    "Từ chối chuyển hướng không an toàn."
                }
                val source = connection.inputStream.bufferedReader(Charsets.UTF_8).use { reader ->
                    val buffer = StringBuilder()
                    val chunk = CharArray(8192)
                    var total = 0
                    while (true) {
                        val count = reader.read(chunk)
                        if (count < 0) break
                        total += count
                        require(total <= MAX_SCRIPT_BYTES) { "Userscript vượt giới hạn 256 KB." }
                        buffer.append(chunk, 0, count)
                    }
                    buffer.toString()
                }
                connection.disconnect()
                require(source.contains("// ==UserScript==") && source.contains("// ==/UserScript==")) {
                    "Tệp không có userscript metadata header."
                }
                val name = Regex("(?m)^\\s*//\\s*@name\\s+(.+)$")
                    .find(source)?.groupValues?.get(1)?.trim()?.take(80)
                    .orEmpty()
                val matches = Regex("(?m)^\\s*//\\s*@match\\s+(.+)$")
                    .findAll(source).map { it.groupValues[1].trim() }.toList()
                require(name.isNotBlank()) { "Userscript thiếu @name." }
                require(matches.isNotEmpty()) { "Userscript phải khai báo ít nhất một @match." }
                require(matches.none { it == "*://*/*" }) {
                    "Không chấp nhận script bên ngoài chạy trên mọi website."
                }
                require(matches.all { isValidMatchPattern(it) }) {
                    "Một @match không hợp lệ; hãy dùng https://example.com/* hoặc *://*.example.com/*."
                }
                val id = "user-" + Integer.toHexString((urlText + source.hashCode()).hashCode())
                val item = Item(id, name, matches.joinToString("\n"), source, true, false)
                val current = all(context).filterNot { it.id == id } + item
                write(context, current)
                "Đã cài “$name”. Script chỉ chạy trên: ${matches.joinToString(", ")}"
            }.getOrElse { "Không cài được userscript: ${it.message ?: "lỗi không xác định"}" }
            main.post { callback(result) }
        }
    }

    private fun isValidMatchPattern(pattern: String): Boolean {
        val regex = Regex("^(\\*|https?)://(\\*\\.)?(\\*|[A-Za-z0-9.-]+)(/.*)$")
        val match = regex.matchEntire(pattern) ?: return false
        val host = match.groupValues[3]
        return host == "*" || (host.contains('.') && !host.startsWith('.') && !host.endsWith('.'))
    }

    private fun matches(pattern: String, page: Uri): Boolean {
        val parsed = Regex("^(\\*|https?)://(\\*\\.)?(\\*|[A-Za-z0-9.-]+)(/.*)$")
            .matchEntire(pattern) ?: return false
        val schemePattern = parsed.groupValues[1]
        val subdomainWildcard = parsed.groupValues[2].isNotEmpty()
        val hostPattern = parsed.groupValues[3].lowercase()
        val pathPattern = parsed.groupValues[4]
        val host = page.host?.lowercase() ?: return false
        if (schemePattern != "*" && !schemePattern.equals(page.scheme, true)) return false
        val hostMatches = when {
            hostPattern == "*" -> true
            subdomainWildcard -> host == hostPattern || host.endsWith(".$hostPattern")
            else -> host == hostPattern
        }
        if (!hostMatches) return false
        val path = page.path.orEmpty().ifBlank { "/" }
        val pathPrefix = pathPattern.substringBefore('*')
        return pathPrefix == "/" || path.startsWith(pathPrefix)
    }

    fun inject(context: Context, webView: WebView, pageUrl: String) {
        val page = runCatching { Uri.parse(pageUrl) }.getOrNull() ?: return
        all(context).filter { item ->
            item.enabled && item.match.lineSequence().any { matches(it, page) }
        }.forEach { item ->
            val escapedId = item.id.replace(Regex("[^A-Za-z0-9_-]"), "")
            val wrapped = "(function(){try{\n" + item.source +
                "\n}catch(e){console.error('NQV userscript $escapedId',e);}})();"
            webView.evaluateJavascript(wrapped, null)
            Log.i("NQV-Userscripts", "INJECTED id=$escapedId host=${page.host.orEmpty()}")
        }
    }
}
