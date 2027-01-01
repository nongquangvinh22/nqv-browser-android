package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.util.Base64
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import org.mlm.adblock.AdblockEngine
import org.mlm.adblock.BlockDecision
import org.mlm.adblock.CosmeticResources
import org.mlm.adblock.RequestTypeMapper
import java.io.File
import java.io.ByteArrayInputStream
import java.nio.charset.Charset
import java.net.HttpURLConnection
import java.net.URL
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors
import java.util.concurrent.locks.ReentrantReadWriteLock

/** Brave adblock-rust JNI engine. Uses network filters and CSS selectors without bundling the upstream GPL scriptlet/redirect resource pack. */
object NativeAdBlockManager {
    private const val TAG = "NQV-AdblockRust"
    private const val PREFS = "nqv_browser"
    private const val KEY_LAST_UPDATE = "adblock_rust_last_update"
    private const val CACHE_DIR = "nqv-adblock-rust"

    private data class Source(
        val id: String,
        val title: String,
        val url: String,
        val license: String,
        val required: Boolean
    )

    // One permissively licensed, balanced network subscription. GPL-3.0 and
    // GPL/CC-BY-SA subscriptions are deliberately excluded from this build.
    private val sources = listOf(
        Source(
            id = "1hosts-lite",
            title = "1Hosts (Lite)",
            url = "https://raw.githubusercontent.com/badmojr/1Hosts/master/Lite/adblock.txt",
            license = "MPL-2.0",
            required = true
        )
    )

    // A minimal built-in network list remains active before the online subscriptions
    // have been downloaded for the first time.
    private val builtInRules = listOf(
        "||doubleclick.net^",
        "||googlesyndication.com^",
        "||googleadservices.com^",
        "||adservice.google.com^",
        "||googletagservices.com^",
        "||adnxs.com^",
        "||taboola.com^",
        "||outbrain.com^",
        "||criteo.com^",
        "||pubmatic.com^",
        "||rubiconproject.com^",
        "||openx.net^",
        "||amazon-adsystem.com^",
        "||scorecardresearch.com^",
        "||quantserve.com^",
        "||adform.net^",
        "||ads-twitter.com^",
        // A deliberately scoped cosmetic fixture validates Rust selector injection in CI.
        "nqv-fixture.test##.nqv-acceptance-cosmetic-test"
    )

    private val initLock = Any()
    private val engineGate = ReentrantReadWriteLock()
    private val refreshExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "NQV-Adblock-Refresh").apply { isDaemon = true }
    }
    private val initializationExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "NQV-Adblock-Init").apply { isDaemon = true }
    }
    private val cosmeticExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "NQV-Adblock-Cosmetic").apply { isDaemon = true }
    }
    private val initializationCallbacksLock = Any()
    private val initializationCallbacks = ArrayList<() -> Unit>()
    @Volatile private var initializationScheduled = false

    @Volatile private var engine: AdblockEngine? = null
    @Volatile private var ready = false
    @Volatile private var cachedRuleCount = 0
    @Volatile private var loadedListCount = 0

    private inline fun <T> measureInitializationPhase(context: Context, phase: String, block: () -> T): T {
        val startedAt = android.os.SystemClock.elapsedRealtime()
        return try {
            block()
        } finally {
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                Log.i(
                    TAG,
                    "INIT_PHASE|phase=$phase|elapsedMs=" +
                        (android.os.SystemClock.elapsedRealtime() - startedAt).coerceAtLeast(0L) +
                        "|thread=" + Thread.currentThread().name
                )
            }
        }
    }

    /** Native JNI/filter setup is disk/CPU work and must not execute on the UI Looper. */
    fun initializeAsync(context: Context, onComplete: (() -> Unit)? = null) {
        val app = context.applicationContext
        var schedule = false
        var alreadyInitialized = false
        synchronized(initializationCallbacksLock) {
            if (engine != null) {
                alreadyInitialized = true
            } else {
                onComplete?.let { initializationCallbacks.add(it) }
                if (!initializationScheduled) {
                    initializationScheduled = true
                    schedule = true
                }
            }
        }
        if (alreadyInitialized) {
            onComplete?.let { callback -> Handler(Looper.getMainLooper()).post { callback() } }
            return
        }
        if (!schedule) return
        initializationExecutor.execute {
            initialize(app)
            val callbacks = synchronized(initializationCallbacksLock) {
                initializationScheduled = false
                initializationCallbacks.toList().also { initializationCallbacks.clear() }
            }
            if (callbacks.isNotEmpty()) {
                Handler(Looper.getMainLooper()).post {
                    callbacks.forEach { callback ->
                        runCatching { callback() }.onFailure {
                            Log.e(TAG, "INITIALIZATION_CALLBACK_FAILED", it)
                        }
                    }
                }
            }
        }
    }

    /**
     * Synchronous entry point is retained for WebView resource-worker calls only.
     * All startup/UI entry points use initializeAsync() or cached read-only state.
     */
    fun initialize(context: Context) {
        if (engine != null) return
        synchronized(initLock) {
            if (engine != null) return
            val initializeStartedAt = android.os.SystemClock.elapsedRealtime()
            runCatching {
                measureInitializationPhase(context, "remove-legacy-cache") {
                    removeDisallowedLegacyCaches(context.applicationContext)
                }
                val created = measureInitializationPhase(context, "rust-engine-create") {
                    AdblockEngine.create()
                }
                val cached = measureInitializationPhase(context, "read-cached-filter-lists") {
                    readCachedLists(context.applicationContext)
                }
                val initialRules = (builtInRules + cached).joinToString("\n")
                val listsLoaded = measureInitializationPhase(context, "rust-load-filter-list") {
                    created.loadFilterList(initialRules)
                }
                check(measureInitializationPhase(context, "load-approved-cosmetic-resources") {
                    loadBundledResources(context.applicationContext, created)
                }) {
                    "Không nạp được tài nguyên cosmetic/scriptlet của adblock-rust."
                }
                if (listsLoaded) {
                    cachedRuleCount = countRules(initialRules)
                    loadedListCount = listOfCachedLists(context.applicationContext).size
                    ready = true
                }
                engine = created
                if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    val probe = measureInitializationPhase(context, "rust-network-self-test") {
                        created.checkNetworkRequest(
                            "https://doubleclick.net/nqv-browser-rust-self-test.png",
                            "https://nqv-fixture.test/browser-fixture.html",
                            "image"
                        )
                    }
                    Log.i(TAG, "INIT ready=$ready listsLoaded=$listsLoaded rules=$cachedRuleCount " +
                        "networkSelfTest.matched=${probe.matched} exception=${probe.exception}")
                }
            }.onFailure {
                Log.e(TAG, "Không thể khởi tạo adblock-rust", it)
                ready = false
            }
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                Log.i(
                    TAG,
                    "INITIALIZE_COMPLETE|elapsedMs=" +
                        (android.os.SystemClock.elapsedRealtime() - initializeStartedAt).coerceAtLeast(0L) +
                        "|ready=$ready|thread=" + Thread.currentThread().name
                )
            }
        }
    }

    fun isReady(context: Context): Boolean = ready

    fun hasCachedRules(context: Context): Boolean =
        listOfCachedLists(context.applicationContext).isNotEmpty()

    fun hasAllRequiredCached(context: Context): Boolean {
        val folder = File(context.applicationContext.filesDir, CACHE_DIR)
        return sources.filter { it.required }.all { source ->
            File(folder, "${source.id}.txt").let { it.isFile && it.length() > 0L }
        }
    }

    fun ruleCount(context: Context): Int = cachedRuleCount

    fun loadedListCount(context: Context): Int = loadedListCount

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
        val decision = checkUrl(context, request.url.toString(), sourcePageUrl, type)
        if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
            request.url.host?.contains("doubleclick.net", ignoreCase = true) == true
        ) {
            Log.i(TAG, "WEBVIEW_REQUEST url=${request.url} source=$sourcePageUrl type=$type matched=${decision.matched} exception=${decision.exception}")
        }
        return decision
    }

    /** Used by the debug emulator workflow to exercise a real EasyList rule through Rust. */
    fun checkUrl(context: Context, url: String, sourceUrl: String, requestType: String): BlockDecision {
        initialize(context.applicationContext)
        val readLock = engineGate.readLock()
        readLock.lock()
        try {
            val current = engine ?: return allowDecision()
            if (!ready) return allowDecision()
            return runCatching { current.checkNetworkRequest(url, sourceUrl, requestType) }
                .getOrElse {
                    Log.w(TAG, "Không thể kiểm tra request $url", it)
                    allowDecision()
                }
        } finally {
            readLock.unlock()
        }
    }

    fun cosmeticResources(context: Context, pageUrl: String): CosmeticResources? {
        // Called from WebViewClient callbacks on the UI Looper: never synchronously
        // initialize JNI/filter state while chrome and navigation are being rendered.
        if (engine == null || !ready) return null
        val readLock = engineGate.readLock()
        readLock.lock()
        try {
            if (!ready) return null
            return runCatching { engine?.cosmeticResources(pageUrl) }
                .onFailure { Log.w(TAG, "Không thể tạo cosmetic rules cho $pageUrl", it) }
                .getOrNull()
        } finally {
            readLock.unlock()
        }
    }

    /** Run JNI selector/scriptlet lookup off-main and deliver only the result on the UI Looper. */
    fun cosmeticResourcesAsync(
        context: Context,
        pageUrl: String,
        callback: (CosmeticResources?) -> Unit
    ) {
        val app = context.applicationContext
        val query: () -> Unit = {
            cosmeticExecutor.execute {
                val startedAt = android.os.SystemClock.elapsedRealtime()
                val resources = cosmeticResources(app, pageUrl)
                if ((app.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    Log.i(TAG, "COSMETIC_LOOKUP|elapsedMs=" +
                        (android.os.SystemClock.elapsedRealtime() - startedAt).coerceAtLeast(0L) +
                        "|thread=" + Thread.currentThread().name + "|url=" + pageUrl.take(160))
                }
                Handler(Looper.getMainLooper()).post { callback(resources) }
            }
        }
        if (engine == null || !ready) initializeAsync(app, query) else query()
    }
    private fun loadBundledResources(context: Context, target: AdblockEngine): Boolean {
        return runCatching {
            val json = context.assets.open("adblock/resources.json")
                .bufferedReader(Charsets.UTF_8).use { it.readText() }
            // This path is shadowed by the project-owned [] asset in app/src/main/assets.
            // The published AAR's bundled resources.json contains GPL-3.0 scriptlet assets;
            // refuse to load it if Gradle ever stops applying the app-over-library overlay.
            check(json.trim() == "[]") {
                "Refusing non-project adblock resource payload; expected the approved empty Resource array."
            }
            val loaded = target.loadResources(json)
            if (loaded) {
                Log.i(TAG, "RESOURCE_CATALOG_LOADED projectOwned=true resources=0 upstreamGplPayload=false")
            }
            loaded
        }.onFailure {
            Log.e(TAG, "Không nạp được resource catalog dự án adblock-rust", it)
        }.getOrDefault(false)
    }

    /** Serve Rust redirect/rewrite decisions to WebView instead of silently dropping them. */
    fun createBlockedResponse(decision: BlockDecision): WebResourceResponse {
        val redirect = decision.redirect
        if (!redirect.isNullOrBlank()) {
            createDataResponse(redirect)?.let { return it }
            return redirectResponse(redirect)
        }
        val rewritten = decision.rewrittenUrl
        if (!rewritten.isNullOrBlank()) return redirectResponse(rewritten)
        return WebResourceResponse(
            "text/plain", "UTF-8", 204, "No Content",
            emptyMap(), ByteArrayInputStream(ByteArray(0))
        )
    }

    private fun redirectResponse(location: String): WebResourceResponse = WebResourceResponse(
        "text/plain", "UTF-8", 302, "Found",
        mapOf("Location" to location, "Cache-Control" to "no-store"),
        ByteArrayInputStream(ByteArray(0))
    )

    private fun createDataResponse(dataUrl: String): WebResourceResponse? {
        if (!dataUrl.startsWith("data:", ignoreCase = true)) return null
        return runCatching {
            val comma = dataUrl.indexOf(',')
            require(comma > 4)
            val metadata = dataUrl.substring(5, comma)
            val payload = dataUrl.substring(comma + 1)
            val mime = metadata.substringBefore(';').ifBlank { "text/plain" }
            val charsetName = Regex("charset=([^;]+)", RegexOption.IGNORE_CASE)
                .find(metadata)?.groupValues?.get(1) ?: "UTF-8"
            val bytes = if (metadata.contains(";base64", ignoreCase = true)) {
                Base64.decode(payload, Base64.DEFAULT)
            } else {
                Uri.decode(payload).toByteArray(Charset.forName(charsetName))
            }
            WebResourceResponse(mime, charsetName, ByteArrayInputStream(bytes))
        }.getOrNull()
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
        if (!folder.exists() && !folder.mkdirs()) {
            Log.e(TAG, "Không tạo được thư mục cache: ${folder.absolutePath}")
            return false
        }

        val combinedById = linkedMapOf<String, String>()
        val missingRequired = mutableListOf<String>()

        // Persist each verified subscription immediately. Previously cache writes
        // happened only after every source downloaded AND Rust accepted the merged
        // ruleset; one unavailable host or a parser rejection therefore erased all
        // successful downloads from disk and left the cache empty.
        for (source in sources) {
            val cache = File(folder, "${source.id}.txt")
            val selected = runCatching { downloadList(source.url) }
                .onSuccess { data ->
                    try {
                        val temporary = File(folder, "${source.id}.txt.tmp")
                        temporary.writeText(data, Charsets.UTF_8)
                        if (!temporary.renameTo(cache)) {
                            cache.writeText(data, Charsets.UTF_8)
                            temporary.delete()
                        }
                        Log.i(TAG, "FILTER_CACHE source=${source.id} bytes=${cache.length()} path=${cache.name}")
                    } catch (error: Exception) {
                        Log.e(TAG, "Không lưu được cache ${source.id}", error)
                    }
                }
                .onFailure { Log.w(TAG, "Tải ${source.title} thất bại; thử cache", it) }
                .getOrNull()
                ?: cache.takeIf { it.isFile && it.length() > 0L }
                    ?.let { runCatching { it.readText(Charsets.UTF_8) }.getOrNull() }

            if (selected.isNullOrBlank()) {
                if (source.required) missingRequired += source.id
                Log.w(TAG, "FILTER_MISSING source=${source.id} required=${source.required}")
            } else {
                combinedById[source.id] = selected
                Log.i(TAG, "FILTER_READY source=${source.id} chars=${selected.length}")
            }
        }

        if (missingRequired.isNotEmpty()) {
            Log.e(TAG, "FILTER_REFRESH_INCOMPLETE missingRequired=${missingRequired.joinToString(",")}; " +
                "cached=${listOfCachedLists(app)}")
            return false
        }

        val combined = (builtInRules + combinedById.values.joinToString("\n\n")).joinToString("\n")
        val next = runCatching { AdblockEngine.create() }.getOrElse {
            Log.e(TAG, "Không tạo được engine adblock-rust", it)
            return false
        }
        if (!runCatching { next.loadFilterList(combined) }.getOrDefault(false)) {
            next.close()
            Log.e(TAG, "adblock-rust từ chối filter lists; subscription cache đã được giữ nguyên")
            return false
        }
        if (!loadBundledResources(app, next)) {
            next.close()
            Log.e(TAG, "Không nạp được tài nguyên cosmetic/scriptlet; subscription cache đã được giữ nguyên")
            return false
        }

        val writeLock = engineGate.writeLock()
        writeLock.lock()
        try {
            val previous = engine
            engine = next
            ready = true
            cachedRuleCount = countRules(combined)
            loadedListCount = combinedById.size
            previous?.takeIf { it !== next }?.close()
        } finally {
            writeLock.unlock()
        }

        app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putLong(KEY_LAST_UPDATE, System.currentTimeMillis()).apply()
        Log.i(TAG, "FILTER_REFRESH_SUCCESS lists=$loadedListCount rules=$cachedRuleCount files=${listOfCachedLists(app)}")
        return true
    }

    private fun downloadList(url: String): String {
        val connection = URL(url).openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects = true
            connection.connectTimeout = 20_000
            connection.readTimeout = 45_000
            connection.setRequestProperty("User-Agent", "NQV Browser/2.0.3 (Android; adblock-rust)")
            connection.setRequestProperty("Accept", "text/plain,*/*;q=0.8")
            if (connection.responseCode != HttpURLConnection.HTTP_OK) {
                error("HTTP ${connection.responseCode} for $url")
            }
            val declaredBytes = connection.contentLengthLong
            require(declaredBytes < 0L || declaredBytes <= MAX_FILTER_LIST_BYTES) {
                "Filter list exceeds the configured size limit: $declaredBytes bytes"
            }
            val output = ByteArrayOutputStream()
            connection.inputStream.use { input ->
                val buffer = ByteArray(8 * 1024)
                var total = 0
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    total += count
                    require(total <= MAX_FILTER_LIST_BYTES) {
                        "Filter list exceeded $MAX_FILTER_LIST_BYTES bytes while downloading"
                    }
                    output.write(buffer, 0, count)
                }
            }
            val text = output.toString(Charsets.UTF_8.name())
            validateFilterList(text, url)
            return text
        } finally {
            connection.disconnect()
        }
    }

    private fun validateFilterList(text: String, source: String) {
        FilterSubscriptionValidator.validate1HostsLite(text, source)
    }

    private fun removeDisallowedLegacyCaches(context: Context) {
        val folder = File(context.filesDir, CACHE_DIR)
        listOf("easylist.txt", "easyprivacy.txt", "ubo-filters.txt", "adguard-base.txt").forEach { name ->
            val legacy = File(folder, name)
            if (legacy.exists() && legacy.delete()) {
                Log.i(TAG, "LEGACY_FILTER_CACHE_REMOVED source=$name reason=license-policy-migration")
            }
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

    private const val MAX_FILTER_LIST_BYTES = 6 * 1024 * 1024
}
