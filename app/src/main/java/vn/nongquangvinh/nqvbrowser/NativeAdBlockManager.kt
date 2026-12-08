package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.webkit.WebResourceRequest
import android.webkit.WebView
import io.github.edsuns.adfilter.AdFilter
import io.github.edsuns.adfilter.Filter
import io.github.edsuns.adfilter.FilterResult
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Native Brave-based content blocker exposed by Edsuns/AdblockAndroid.
 *
 * Filter data is downloaded and installed by the library's WorkManager workers,
 * then stored locally by its binary data store so installed rules remain usable offline.
 */
object NativeAdBlockManager {
    private const val PREFS = "nqv_browser"
    private const val KEY_LAST_UPDATE = "native_filter_update_at"
    private const val UPDATE_INTERVAL_MS = 24L * 60L * 60L * 1000L

    private data class Source(val name: String, val url: String)

    private val sources = listOf(
        Source("EasyList", "https://easylist.to/easylist/easylist.txt"),
        Source("EasyPrivacy", "https://easylist.to/easylist/easyprivacy.txt"),
        Source("uBlock Origin · Filters", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt"),
        Source("uBlock Origin · Privacy", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/privacy.txt"),
        Source("AdGuard Base", "https://filters.adtidy.org/extension/chromium/filters/2.txt"),
        Source("AdGuard Tracking Protection", "https://filters.adtidy.org/extension/chromium/filters/3.txt"),
        Source("AdGuard Mobile Ads", "https://filters.adtidy.org/extension/chromium/filters/11.txt")
    )

    private val initialized = AtomicBoolean(false)

    @Volatile
    private var instance: AdFilter? = null

    fun initialize(context: Context) {
        if (!initialized.compareAndSet(false, true)) return
        val appContext = context.applicationContext
        try {
            val filter = AdFilter.create(appContext)
            instance = filter
            val prefs = appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            filter.viewModel.isEnabled.postValue(prefs.getBoolean("adblock_enabled", true))

            val existing = filter.viewModel.filters.value?.values.orEmpty()
            var addedAny = false
            for (source in sources) {
                val subscription: Filter = existing.firstOrNull { it.url == source.url }
                    ?: filter.viewModel.addFilter(source.name, source.url).also { addedAny = true }
                if (!subscription.hasDownloaded() && !subscription.downloadState.isRunning) {
                    filter.viewModel.download(subscription.id)
                }
            }

            val lastUpdate = prefs.getLong(KEY_LAST_UPDATE, 0L)
            val stale = System.currentTimeMillis() - lastUpdate >= UPDATE_INTERVAL_MS
            if (stale && !addedAny) {
                downloadAll(filter)
            }
            if (stale || addedAny) {
                prefs.edit().putLong(KEY_LAST_UPDATE, System.currentTimeMillis()).apply()
            }
        } catch (error: Throwable) {
            initialized.set(false)
            instance = null
            android.util.Log.e("NQV-AdBlock", "Could not initialize native filter engine", error)
        }
    }

    fun getOrNull(context: Context): AdFilter? {
        if (instance == null) initialize(context.applicationContext)
        return instance
    }

    fun setupWebView(context: Context, webView: WebView) {
        getOrNull(context)?.setupWebView(webView)
    }

    fun shouldIntercept(
        context: Context,
        webView: WebView,
        request: WebResourceRequest
    ): FilterResult? = getOrNull(context)?.shouldIntercept(webView, request)

    fun performScript(context: Context, webView: WebView?, url: String?) {
        getOrNull(context)?.performScript(webView, url)
    }

    fun setEnabled(context: Context, enabled: Boolean) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean("adblock_enabled", enabled).apply()
        getOrNull(context)?.viewModel?.isEnabled?.postValue(enabled)
    }

    fun ruleCount(context: Context): Int {
        return getOrNull(context)?.viewModel?.filters?.value?.values?.sumOf { it.filtersCount } ?: 0
    }

    fun refresh(context: Context, callback: (String) -> Unit) {
        val filter = getOrNull(context)
        if (filter == null) {
            callback("Engine chặn quảng cáo native chưa khởi tạo được.")
            return
        }
        downloadAll(filter)
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putLong(KEY_LAST_UPDATE, System.currentTimeMillis()).apply()
        callback("Đã đưa ${sources.size} danh sách lọc vào hàng đợi cập nhật. Các quy tắc đã lưu vẫn dùng được khi ngoại tuyến.")
    }

    /**
     * Called by the daily WorkManager task. The library downloads and installs the
     * subscriptions itself; its last installed filter data remains on disk for offline use.
     */
    fun refreshFromWorker(context: Context): Boolean {
        val filter = getOrNull(context) ?: return false
        return runCatching {
            downloadAll(filter)
            context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .edit().putLong(KEY_LAST_UPDATE, System.currentTimeMillis()).apply()
            true
        }.getOrDefault(false)
    }

    private fun downloadAll(filter: AdFilter) {
        val subscriptions = filter.viewModel.filters.value?.values.orEmpty()
        for (source in sources) {
            val subscription = subscriptions.firstOrNull { it.url == source.url } ?: continue
            if (!subscription.downloadState.isRunning) {
                filter.viewModel.download(subscription.id)
            }
        }
    }
}
