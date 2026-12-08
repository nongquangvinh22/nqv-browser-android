package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.webkit.WebResourceRequest
import org.mlm.adblock.AdblockEngine
import org.mlm.adblock.BlockDecision
import org.mlm.adblock.CosmeticResources
import org.mlm.adblock.RequestTypeMapper
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/** Brave adblock-rust JNI engine. Optional GPL-3.0 scriptlet resources are not packaged or loaded. */
object NativeAdBlockManager {
    private const val TAG = "NQV-AdblockRust"
    private const val PREFS = "nqv_browser"
    private const val KEY_LAST_UPDATE = "adblock_rust_last_update"
    private const val CACHE_DIR = "nqv-adblock-rust"

    private data class Source(val id: String, val title: String, val url: String, val required: Boolean)

    private val sources = listOf(
        Source("easylist", "EasyList", "https://easylist.to/easylist/easylist.txt", true),
        Source("easyprivacy", "EasyPrivacy", "https://easylist.to/easylist/easyprivacy.txt", true),
        Source("ubo-filters", "uBlock Origin · Filters", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt", true),
        Source("ubo-privacy", "uBlock Origin · Privacy", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/privacy.txt", false),
        Source("adguard-base", "AdGuard Base", "https://filters.adtidy.org/extension/chromium/filters/2.txt", true),
        Source("adguard-tracking", "AdGuard Tracking Protection", "https://filters.adtidy.org/extension/chromium/filters/3.txt", false),
        Source("adguard-mobile", "AdGuard Mobile Ads", "https://filters.adtidy.org/extension/chromium/filters/11.txt", false)
    )

    private val lock = Any()
    private val refreshExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "NQV-Adblock-Refresh").apply { isDaemon = true }
    }

    @Volatile private var engine: AdblockEngine? = null
    @Volatile private var ready = false
    @Volatile private var cachedRuleCount = 0
    @Volatile private var loadedListCount = 0

    fun initialize(context: Context) {
        if (engine != null) return
        synchronized(lock) {
            if (engine != null) return
            runCatching {
                val created = AdblockEngine.create()
                created.loadResources("[]")
                val cached = readCachedLists(context.applicationContext)
                if (cached.isNotBlank() && created.loadFilterList(cached)) {
                    cachedRuleCount = countRules(cached)
                    loadedListCount = listOfCachedLists(context.applicationContext).size
                    ready = true
                }
                engine = created
            }.onFailure {
                Log.e(TAG, "Không thể khởi tạo adblock-rust", it)
                ready = false
            }
        }
    }

    fun isReady(context: Context): Boolean {
        initialize(context.applicationContext)
        return ready
    }

    fun hasCachedRules(context: Context): Boolean =
        listOfCachedLists(context.applicationContext).isNotEmpty()

    fun ruleCount(context: Context): Int {
        initialize(context.applicationContext)
        return cachedRuleCount
    }

    fun loadedListCount(context: Context): Int {
        initialize(context.applicationContext)
        return loadedListCount
    }

    fun lastUpdatedText(context: Context): String {
        val stamp = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getLong(KEY_LAST_UPDATE, 0L)
        if (stamp <= 0L) return "Chưa cập nhật"
        return java.text.SimpleDateFormat("dd/MM/yyyy · HH:mm", java.util.Locale.getDefault())
            .format(java.util.Date(stamp))
    }

    fun checkRequest(context: Context, request: WebResourceRequest, sourcePageUrl: String): BlockDecision {
        initialize(context.applicationContext)
        val accept = request.requestHeaders.entries
            .firstOrNull { it.key.equals("Accept", ignoreCase = true) }?.value
        val type = if (request.isForMainFrame) "document" else RequestTypeMapper.from(request.url, accept)
        return checkUrl(context, request.url.toString(), sourcePageUrl, type)
    }

    /** Used by the debug emulator workflow to exercise a real EasyList rule through Rust. */
    fun checkUrl(context: Context, url: String, sourceUrl: String, requestType: String): BlockDecision {
        initialize(context.applicationContext)
        synchronized(lock) {
            val current = engine ?: return allowDecision()
            if (!ready) return allowDecision()
            return runCatching { current.checkNetworkRequest(url, sourceUrl, requestType) }
                .getOrElse {
                    Log.w(TAG, "Không thể kiểm tra request $url", it)
                    allowDecision()
                }
        }
    }

    fun cosmeticResources(context: Context, pageUrl: String): CosmeticResources? {
        initialize(context.applicationContext)
        synchronized(lock) {
            if (!ready) return null
            return runCatching { engine?.cosmeticResources(pageUrl) }
                .onFailure { Log.w(TAG, "Không thể tạo cosmetic rules cho $pageUrl", it) }
                .getOrNull()
        }
    }

    fun setEnabled(context: Context, enabled: Boolean) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean("adblock_enabled", enabled).apply()
    }

    fun refresh(context: Context, callback: (String) -> Unit) {
        val app = context.applicationContext
        refreshExecutor.execute {
            val ok = refreshFromWorker(app)
            val message = if (ok) {
                "Đã cập nhật $loadedListCount danh sách lọc, $cachedRuleCount quy tắc."
            } else {
                "Cập nhật chưa hoàn tất; cache hiện có vẫn được giữ lại."
            }
            Handler(Looper.getMainLooper()).post { callback(message) }
        }
    }

    fun refreshFromWorker(context: Context): Boolean {
        val app = context.applicationContext
        initialize(app)
        val folder = File(app.filesDir, CACHE_DIR)
        if (!folder.exists() && !folder.mkdirs()) return false

        val combinedById = linkedMapOf<String, String>()
        val downloaded = mutableMapOf<String, String>()
        for (source in sources) {
            val cache = File(folder, "${source.id}.txt")
            val fresh = runCatching { downloadList(source.url) }
                .onFailure { Log.w(TAG, "Tải ${source.title} thất bại; thử cache", it) }
                .getOrNull()
            val selected = if (fresh != null) {
                downloaded[source.id] = fresh
                fresh
            } else {
                cache.takeIf { it.isFile && it.length() > 0L }
                    ?.let { runCatching { it.readText(Charsets.UTF_8) }.getOrNull() }
            }
            if (selected.isNullOrBlank()) {
                if (source.required) return false
            } else {
                combinedById[source.id] = selected
            }
        }

        if (sources.filter { it.required }.any { it.id !in combinedById }) return false
        val combined = combinedById.values.joinToString("\n\n")
        val next = runCatching { AdblockEngine.create() }.getOrElse {
            Log.e(TAG, "Không tạo được engine adblock-rust", it)
            return false
        }
        runCatching { next.loadResources("[]") }
        if (!runCatching { next.loadFilterList(combined) }.getOrDefault(false)) {
            next.close()
            Log.e(TAG, "adblock-rust từ chối filter lists")
            return false
        }

        synchronized(lock) {
            val previous = engine
            engine = next
            ready = true
            cachedRuleCount = countRules(combined)
            loadedListCount = combinedById.size
            previous?.takeIf { it !== next }?.close()
        }

        for ((id, data) in downloaded) {
            val temp = File(folder, "$id.txt.tmp")
            val destination = File(folder, "$id.txt")
            runCatching {
                temp.writeText(data, Charsets.UTF_8)
                if (!temp.renameTo(destination)) {
                    destination.writeText(data, Charsets.UTF_8)
                    temp.delete()
                }
            }.onFailure { Log.w(TAG, "Không lưu được cache $id", it) }
        }

        app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putLong(KEY_LAST_UPDATE, System.currentTimeMillis()).apply()
        Log.i(TAG, "Nạp $loadedListCount lists / $cachedRuleCount rules")
        return true
    }

    private fun downloadList(url: String): String {
        val connection = URL(url).openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects = true
            connection.connectTimeout = 20_000
            connection.readTimeout = 45_000
            connection.setRequestProperty("User-Agent", "NQV Browser/1.3.0 (Android; adblock-rust)")
            connection.setRequestProperty("Accept", "text/plain,*/*;q=0.8")
            if (connection.responseCode != HttpURLConnection.HTTP_OK) {
                error("HTTP ${connection.responseCode} for $url")
            }
            val text = connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            require(text.length > 100) { "Filter list unexpectedly short: $url" }
            return text
        } finally {
            connection.disconnect()
        }
    }

    private fun listOfCachedLists(context: Context): List<String> {
        val folder = File(context.filesDir, CACHE_DIR)
        return sources.mapNotNull { source ->
            File(folder, "${source.id}.txt").takeIf { it.isFile && it.length() > 0L }?.name
        }
    }

    private fun readCachedLists(context: Context): String {
        val folder = File(context.filesDir, CACHE_DIR)
        return sources.mapNotNull { source ->
            File(folder, "${source.id}.txt").takeIf { it.isFile && it.length() > 0L }
                ?.let { runCatching { it.readText(Charsets.UTF_8) }.getOrNull() }
        }.joinToString("\n\n")
    }

    private fun countRules(text: String): Int = text.lineSequence().count { line ->
        val rule = line.trim()
        rule.isNotEmpty() && !rule.startsWith("!") && !rule.startsWith("[")
    }

    private fun allowDecision() = BlockDecision(false, false, null, null, false)
}
