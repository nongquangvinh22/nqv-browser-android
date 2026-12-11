package vn.nongquangvinh.nqvbrowser

import android.content.Context
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.nl.languageid.LanguageIdentification
import com.google.mlkit.nl.languageid.LanguageIdentifier
import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.TranslateLanguage
import com.google.mlkit.nl.translate.Translator
import com.google.mlkit.nl.translate.TranslatorOptions
import java.util.concurrent.ConcurrentHashMap

/**
 * On-device web-page translation. Language ID is bundled; language-pair models are
 * downloaded on first use and remain available offline after that download completes.
 */
internal class PageTranslationEngine(context: Context) : AutoCloseable {
    private val languageIdentifier: LanguageIdentifier = LanguageIdentification.getClient()
    private val translators = ConcurrentHashMap<String, Translator>()

    fun translateToVietnamese(
        sourceTexts: List<String>,
        onComplete: (translated: List<String>?, sourceLanguage: String?, error: String?) -> Unit
    ) {
        val texts = sourceTexts.map { it.trim() }.filter { it.length >= 2 }.take(2000)
        if (texts.isEmpty()) {
            onComplete(emptyList(), null, "Trang không có đoạn văn bản phù hợp để dịch.")
            return
        }
        val languageSample = texts.asSequence()
            .filter { it.length >= 8 }
            .take(18)
            .joinToString(" ")
            .take(3500)
        if (languageSample.length < 20) {
            onComplete(null, null, "Không đủ văn bản để nhận diện ngôn ngữ.")
            return
        }

        languageIdentifier.identifyLanguage(languageSample)
            .addOnSuccessListener { languageTag ->
                if (languageTag == "und") {
                    onComplete(null, languageTag, "Không nhận diện được ngôn ngữ của trang.")
                    return@addOnSuccessListener
                }
                val sourceLanguage = TranslateLanguage.fromLanguageTag(languageTag)
                if (sourceLanguage.isNullOrBlank()) {
                    onComplete(null, languageTag, "Ngôn ngữ này chưa được bộ dịch hỗ trợ.")
                    return@addOnSuccessListener
                }
                if (sourceLanguage == TranslateLanguage.VIETNAMESE) {
                    onComplete(texts, languageTag, null)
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
                // Keep the model download explicit so the user sees progress/errors;
                // no cloud request is made for the text being translated.
                translator.downloadModelIfNeeded(DownloadConditions.Builder().build())
                    .addOnSuccessListener {
                        translateInBatches(
                            translator = translator,
                            texts = texts,
                            sourceLanguage = languageTag,
                            offset = 0,
                            translated = ArrayList(texts.size),
                            onComplete = onComplete
                        )
                    }
                    .addOnFailureListener { error ->
                        onComplete(null, languageTag, error.message ?: "Không tải được mô hình dịch.")
                    }
            }
            .addOnFailureListener { error ->
                onComplete(null, null, error.message ?: "Không nhận diện được ngôn ngữ.")
            }
    }

    private fun translateInBatches(
        translator: Translator,
        texts: List<String>,
        sourceLanguage: String,
        offset: Int,
        translated: MutableList<String>,
        onComplete: (translated: List<String>?, sourceLanguage: String?, error: String?) -> Unit
    ) {
        if (offset >= texts.size) {
            onComplete(translated, sourceLanguage, null)
            return
        }
        val end = minOf(offset + 40, texts.size)
        val tasks = texts.subList(offset, end).map { translator.translate(it) }
        Tasks.whenAllSuccess<String>(tasks)
            .addOnSuccessListener { batch ->
                translated.addAll(batch)
                translateInBatches(
                    translator, texts, sourceLanguage, end, translated, onComplete
                )
            }
            .addOnFailureListener { error ->
                onComplete(null, sourceLanguage, error.message ?: "Không dịch được nội dung trang.")
            }
    }

    override fun close() {
        translators.values.forEach { runCatching { it.close() } }
        translators.clear()
        languageIdentifier.close()
    }
}
