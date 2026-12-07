package vn.nongquangvinh.nqvbrowser

import android.content.Context
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

object FilterUpdater {
    private const val MAX_BYTES_PER_LIST = 8 * 1024 * 1024
    private const val MAX_AGE_MS = 24L * 60L * 60L * 1000L
    private val executor = Executors.newSingleThreadExecutor()

    private val sources = listOf(
        "https://easylist.to/easylist/easylist.txt" to "easylist.txt",
        "https://easylist.to/easylist/easyprivacy.txt" to "easyprivacy.txt"
    )

    data class Result(val updated: Boolean, val rules: Int, val message: String)

    fun loadCached(context: Context, engine: AdBlockEngine) {
        val directory = File(context.filesDir, "filters")
        val sourcesOnDisk = sources.map { File(directory, it.second) }
            .filter { it.isFile && it.length() > 0L }
        if (sourcesOnDisk.isNotEmpty()) {
            engine.replaceWithSources(sourcesOnDisk.map { file -> file.useLines { it.toList().asSequence() } })
        }
    }

    fun refreshIfStale(context: Context, engine: AdBlockEngine, callback: (Result) -> Unit) {
        val prefs = context.getSharedPreferences("nqv_browser", Context.MODE_PRIVATE)
        val lastUpdate = prefs.getLong("filters_updated_at", 0L)
        if (System.currentTimeMillis() - lastUpdate < MAX_AGE_MS) return
        refresh(context, engine, callback)
    }

    fun refresh(context: Context, engine: AdBlockEngine, callback: (Result) -> Unit) {
        executor.execute {
            val directory = File(context.filesDir, "filters")
            if (!directory.exists()) directory.mkdirs()
            var successCount = 0
            var lastError = "Không tải được danh sách lọc mới. Vẫn giữ danh sách đang có."

            for ((source, fileName) in sources) {
                val target = File(directory, fileName)
                val temporary = File(directory, "$fileName.tmp")
                try {
                    val connection = (URL(source).openConnection() as HttpURLConnection).apply {
                        connectTimeout = 12_000
                        readTimeout = 18_000
                        requestMethod = "GET"
                        setRequestProperty("User-Agent", "NQV-Browser/1.0 (Android; filter-list updater)")
                        setRequestProperty("Accept", "text/plain,*/*;q=0.8")
                    }
                    connection.inputStream.use { input ->
                        temporary.outputStream().buffered().use { output ->
                            val buffer = ByteArray(16 * 1024)
                            var total = 0
                            while (true) {
                                val read = input.read(buffer)
                                if (read < 0) break
                                total += read
                                require(total <= MAX_BYTES_PER_LIST) { "Danh sách lọc vượt giới hạn an toàn." }
                                output.write(buffer, 0, read)
                            }
                        }
                    }
                    connection.disconnect()
                    val lineCount = temporary.useLines { lines -> lines.count { it.isNotBlank() && !it.trim().startsWith("!") } }
                    require(lineCount >= 100) { "Nguồn trả về quá ít quy tắc lọc." }
                    if (target.exists()) target.delete()
                    check(temporary.renameTo(target)) { "Không thể lưu danh sách lọc." }
                    successCount++
                } catch (error: Exception) {
                    temporary.delete()
                    lastError = error.message ?: lastError
                }
            }

            val cachedFiles = sources.map { File(directory, it.second) }.filter { it.isFile && it.length() > 0L }
            if (cachedFiles.isNotEmpty()) {
                engine.replaceWithSources(cachedFiles.map { file ->
                    file.useLines { lines -> lines.toList().asSequence() }
                })
            }
            if (successCount > 0) {
                context.getSharedPreferences("nqv_browser", Context.MODE_PRIVATE)
                    .edit().putLong("filters_updated_at", System.currentTimeMillis()).apply()
            }
            val result = if (successCount > 0) {
                Result(true, engine.ruleCount, "Đã cập nhật $successCount nguồn danh sách lọc.")
            } else {
                Result(false, engine.ruleCount, lastError)
            }
            android.os.Handler(context.mainLooper).post { callback(result) }
        }
    }
}
