package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.google.android.gms.tasks.Task
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.nl.languageid.LanguageIdentification
import com.google.mlkit.nl.languageid.LanguageIdentifier
import com.google.mlkit.nl.translate.TranslateLanguage
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.Translator
import com.google.mlkit.nl.translate.TranslatorOptions
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

/**
 * On-device web-page translation. Language identification is performed locally;
 * the translation model downloads on demand before translating.
 *
 * Each asynchronous phase has a bounded timeout and emits a stage marker. This makes
 * a missing model download distinguishable from WebView extraction or DOM-apply errors.
 */
internal class PageTranslationEngine(context: Context) : AutoCloseable {
    private val appContext = context.applicationContext
    private val languageIdentifier: LanguageIdentifier = LanguageIdentification.getClient()
    private val translators = ConcurrentHashMap<String, Translator>()
    private val mainHandler = Handler(Looper.getMainLooper())

    fun translateToVietnamese(
        sourceTexts: List<String>,
        onComplete: (translated: List<String>?, sourceLanguage: String?, error: String?) -> Unit
    ) {
        val requestId = System.nanoTime().toString()
        val texts = sourceTexts.map { it.trim() }.filter { it.length >= 2 }.take(2000)
        if (texts.isEmpty()) {
            Log.w(TAG, "TRANSLATION_REJECTED request=" + requestId + " reason=no_text_nodes")
            onComplete(emptyList(), null, "Trang không có đoạn văn bản phù hợp để dịch.")
            return
        }

        val languageSample = texts.asSequence()
            .filter { it.length >= 8 }
            .take(18)
            .joinToString(" ")
            .take(3500)
        if (languageSample.length < 20) {
            Log.w(TAG, "TRANSLATION_REJECTED request=" + requestId + " reason=language_sample_too_short chars=" + languageSample.length)
            onComplete(null, null, "Không đủ văn bản để nhận diện ngôn ngữ.")
            return
        }

        logNetworkState(requestId)
        val terminal = AtomicBoolean(false)
        val sourceTag = AtomicReference<String?>(null)
        var activeTimeout: Runnable? = null

        fun armTimeout(stage: String, timeoutMs: Long) {
            activeTimeout?.let(mainHandler::removeCallbacks)
            Log.i(TAG, "TRANSLATION_STAGE_START request=" + requestId + " stage=" + stage + " timeoutMs=" + timeoutMs)
            val timeout = Runnable {
                if (terminal.compareAndSet(false, true)) {
                    Log.e(TAG, "TRANSLATION_STAGE_TIMEOUT request=" + requestId + " stage=" + stage + " timeoutMs=" + timeoutMs)
                    onComplete(
                        null,
                        sourceTag.get(),
                        "Quá thời gian ở bước " + stage + ". Hãy kiểm tra kết nối Internet và dịch vụ Google trên thiết bị."
                    )
                }
            }
            activeTimeout = timeout
            mainHandler.postDelayed(timeout, timeoutMs)
        }

        fun finish(translated: List<String>?, language: String?, error: String?) {
            if (!terminal.compareAndSet(false, true)) return
            activeTimeout?.let(mainHandler::removeCallbacks)
            if (translated == null) {
                Log.e(TAG, "TRANSLATION_TERMINAL_FAILURE request=" + requestId + " language=" + language + " error=" + error)
            } else {
                Log.i(TAG, "TRANSLATION_ENGINE_COMPLETED request=" + requestId + " language=" + language + " nodes=" + translated.size)
            }
            onComplete(translated, language, error)
        }

        fun fail(stage: String, error: Exception, language: String? = sourceTag.get()) {
            Log.e(
                TAG,
                "TRANSLATION_STAGE_FAILED request=" + requestId +
                    " stage=" + stage +
                    " type=" + error.javaClass.simpleName +
                    " message=" + error.message,
                error
            )
            finish(null, language, "Lỗi ở bước " + stage + ": " + (error.message ?: error.javaClass.simpleName))
        }

        Log.i(TAG, "TRANSLATION_ENGINE_START request=" + requestId + " nodes=" + texts.size + " chars=" + texts.sumOf { it.length })
        armTimeout("language-identification", LANGUAGE_ID_TIMEOUT_MS)
        try {
            languageIdentifier.identifyLanguage(languageSample)
                .addOnSuccessListener { languageTag ->
                    if (terminal.get()) return@addOnSuccessListener
                    Log.i(TAG, "TRANSLATION_LANGUAGE_IDENTIFIED request=" + requestId + " tag=" + languageTag)
                    if (languageTag == "und") {
                        finish(null, languageTag, "Không nhận diện được ngôn ngữ của trang.")
                        return@addOnSuccessListener
                    }
                    val sourceLanguage = TranslateLanguage.fromLanguageTag(languageTag)
                    if (sourceLanguage.isNullOrBlank()) {
                        finish(null, languageTag, "Ngôn ngữ này chưa được bộ dịch hỗ trợ.")
                        return@addOnSuccessListener
                    }
                    sourceTag.set(languageTag)
                    if (sourceLanguage == TranslateLanguage.VIETNAMESE) {
                        finish(texts, languageTag, null)
                        return@addOnSuccessListener
                    }

                    val translator = translators.getOrPut(sourceLanguage) {
                        Translation.getClient(
                            TranslatorOptions.Builder()
                                .setSourceLanguage(sourceLanguage)
                                .setTargetLanguage(TranslateLanguage.VIETNAMESE)
                                .build()
                        )
                    }

                    Log.i(TAG, "TRANSLATION_MODEL_DOWNLOAD_REQUEST request=" + requestId + " source=" + sourceLanguage + " target=vi")
                    armTimeout("translation-model-download", MODEL_DOWNLOAD_TIMEOUT_MS)
                    // No Wi-Fi-only condition: start as soon as a usable network exists.
                    translator.downloadModelIfNeeded()
                        .addOnSuccessListener {
                            if (terminal.get()) return@addOnSuccessListener
                            Log.i(TAG, "TRANSLATION_MODEL_READY request=" + requestId + " source=" + sourceLanguage + " target=vi")
                            translateInBatches(
                                requestId = requestId,
                                translator = translator,
                                texts = texts,
                                sourceLanguageTag = languageTag,
                                offset = 0,
                                translated = ArrayList(texts.size),
                                onBatchStart = { start, end ->
                                    armTimeout("translate-batch-" + (start + 1) + "-" + end, TRANSLATION_BATCH_TIMEOUT_MS)
                                },
                                isTerminal = { terminal.get() },
                                onComplete = { translated, error ->
                                    if (error != null) fail("translation", error, languageTag)
                                    else finish(translated, languageTag, null)
                                }
                            )
                        }
                        .addOnFailureListener { error ->
                            if (!terminal.get()) fail("translation-model-download", error, languageTag)
                        }
                }
                .addOnFailureListener { error ->
                    if (!terminal.get()) fail("language-identification", error)
                }
        } catch (error: Exception) {
            fail("language-identification-init", error)
        }
    }

    private fun translateInBatches(
        requestId: String,
        translator: Translator,
        texts: List<String>,
        sourceLanguageTag: String,
        offset: Int,
        translated: MutableList<String>,
        onBatchStart: (start: Int, end: Int) -> Unit,
        isTerminal: () -> Boolean,
        onComplete: (translated: List<String>?, error: Exception?) -> Unit
    ) {
        if (isTerminal()) return
        if (offset >= texts.size) {
            onComplete(translated, null)
            return
        }
        val end = minOf(offset + BATCH_SIZE, texts.size)
        Log.i(TAG, "TRANSLATION_BATCH_START request=" + requestId + " language=" + sourceLanguageTag + " start=" + (offset + 1) + " end=" + end)
        onBatchStart(offset, end)
        try {
            val tasks: List<Task<String>> = texts.subList(offset, end).map { translator.translate(it) }
            Tasks.whenAllSuccess<String>(tasks)
                .addOnSuccessListener { batch ->
                    if (isTerminal()) return@addOnSuccessListener
                    translated.addAll(batch)
                    Log.i(TAG, "TRANSLATION_BATCH_COMPLETED request=" + requestId + " language=" + sourceLanguageTag + " completed=" + translated.size + "/" + texts.size)
                    translateInBatches(
                        requestId, translator, texts, sourceLanguageTag, end, translated,
                        onBatchStart, isTerminal, onComplete
                    )
                }
                .addOnFailureListener { error ->
                    if (!isTerminal()) onComplete(null, error)
                }
        } catch (error: Exception) {
            if (!isTerminal()) onComplete(null, error)
        }
    }

    private fun logNetworkState(requestId: String) {
        val manager = appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
        val network = manager?.activeNetwork
        val capabilities = if (manager != null && network != null) manager.getNetworkCapabilities(network) else null
        Log.i(
            TAG,
            "TRANSLATION_NETWORK request=" + requestId +
                " active=" + (network != null) +
                " internet=" + (capabilities?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true) +
                " validated=" + (capabilities?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true) +
                " notMetered=" + (capabilities?.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED) == true)
        )
    }

    override fun close() {
        translators.values.forEach { runCatching { it.close() } }
        translators.clear()
        languageIdentifier.close()
        mainHandler.removeCallbacksAndMessages(null)
        Log.i(TAG, "TRANSLATION_ENGINE_CLOSED")
    }

    private companion object {
        const val TAG = "NQV-Translate"
        const val LANGUAGE_ID_TIMEOUT_MS = 20_000L
        const val MODEL_DOWNLOAD_TIMEOUT_MS = 75_000L
        const val TRANSLATION_BATCH_TIMEOUT_MS = 30_000L
        const val BATCH_SIZE = 40
    }
}
