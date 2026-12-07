package vn.nongquangvinh.nqvbrowser

import java.net.URI
import java.util.Locale
import java.util.concurrent.atomic.AtomicReference
import java.util.regex.Pattern

/**
 * A compact EasyList-compatible network rule matcher.
 *
 * It intentionally implements the high-value static network subset (host anchors,
 * wildcards, separators, exceptions, resource types, third-party and domain options).
 * Unsupported cosmetic/scriptlet directives are ignored rather than guessed.
 */
class AdBlockEngine {
    enum class ResourceType {
        DOCUMENT, SCRIPT, IMAGE, STYLESHEET, XHR, SUBDOCUMENT, MEDIA, FONT, OTHER
    }

    private data class Rule(
        val id: Int,
        val exception: Boolean,
        val pattern: Pattern,
        val hostKey: String?,
        val keywordKey: String?,
        val includedTypes: Set<ResourceType>,
        val excludedTypes: Set<ResourceType>,
        val thirdParty: Boolean?,
        val includedDomains: Set<String>,
        val excludedDomains: Set<String>
    ) {
        fun applies(url: String, pageHost: String, resourceType: ResourceType, isThirdParty: Boolean): Boolean {
            if (includedTypes.isNotEmpty() && resourceType !in includedTypes) return false
            if (resourceType in excludedTypes) return false
            if (thirdParty != null && thirdParty != isThirdParty) return false
            if (includedDomains.isNotEmpty() && includedDomains.none { matchesDomain(pageHost, it) }) return false
            if (excludedDomains.any { matchesDomain(pageHost, it) }) return false
            return pattern.matcher(url).find()
        }
    }

    private data class Snapshot(
        val byHost: Map<String, List<Rule>>,
        val byKeyword: Map<String, List<Rule>>,
        val shortRules: List<Rule>,
        val ruleCount: Int
    )

    private val builtinLines = sequenceOf(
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
        "||connect.facebook.net/*/tr^\$script,third-party"
    )

    private val active = AtomicReference(buildSnapshot(builtinLines))

    val ruleCount: Int get() = active.get().ruleCount

    fun replaceWithLines(lines: Sequence<String>) {
        active.set(buildSnapshot(builtinLines + lines))
    }

    fun replaceWithSources(sourceLines: List<Sequence<String>>) {
        val all = ArrayList<String>()
        all.addAll(builtinLines)
        sourceLines.forEach { all.addAll(it.toList()) }
        active.set(buildSnapshot(all.asSequence()))
    }

    fun shouldBlock(
        requestUrl: String,
        pageUrl: String,
        resourceType: ResourceType,
        isMainFrame: Boolean = false
    ): Boolean {
        if (isMainFrame || requestUrl.isBlank()) return false
        val snapshot = active.get()
        if (snapshot.ruleCount == 0) return false

        val requestHost = hostOf(requestUrl)
        val pageHost = hostOf(pageUrl)
        if (requestHost.isEmpty()) return false
        val isThirdParty = pageHost.isNotEmpty() && !sameSite(requestHost, pageHost)
        val normalizedUrl = requestUrl.lowercase(Locale.ROOT)
        val candidates = collectCandidates(snapshot, requestHost, normalizedUrl)

        // Allow rules take precedence over ordinary blocking rules.
        if (candidates.any { it.exception && it.applies(normalizedUrl, pageHost, resourceType, isThirdParty) }) {
            return false
        }
        return candidates.any { !it.exception && it.applies(normalizedUrl, pageHost, resourceType, isThirdParty) }
    }

    private fun collectCandidates(snapshot: Snapshot, host: String, url: String): List<Rule> {
        val found = LinkedHashMap<Int, Rule>()
        val labels = host.split('.')
        for (index in labels.indices) {
            val suffix = labels.drop(index).joinToString(".")
            snapshot.byHost[suffix]?.forEach { found[it.id] = it }
        }
        if (url.length >= 3) {
            val seenKeys = HashSet<String>()
            for (index in 0..url.length - 3) {
                val key = url.substring(index, index + 3)
                if (seenKeys.add(key)) snapshot.byKeyword[key]?.forEach { found[it.id] = it }
            }
        }
        snapshot.shortRules.forEach { found[it.id] = it }
        return found.values.toList()
    }

    private fun buildSnapshot(lines: Sequence<String>): Snapshot {
        val byHost = HashMap<String, MutableList<Rule>>()
        val byKeyword = HashMap<String, MutableList<Rule>>()
        val shortRules = ArrayList<Rule>()
        val parsed = parseRules(lines)
        for (rule in parsed) {
            when {
                rule.hostKey != null -> byHost.getOrPut(rule.hostKey) { ArrayList() }.add(rule)
                rule.keywordKey != null -> byKeyword.getOrPut(rule.keywordKey) { ArrayList() }.add(rule)
                else -> shortRules.add(rule)
            }
        }
        return Snapshot(byHost, byKeyword, shortRules, parsed.size)
    }

    private fun parseRules(lines: Sequence<String>): List<Rule> {
        val out = ArrayList<Rule>()
        var id = 0
        for (rawLine in lines) {
            val line = rawLine.trim()
            if (line.isEmpty() || line.startsWith("!") || line.startsWith("[") ||
                line.startsWith("#") || line.contains("##") || line.contains("#@#") ||
                line.startsWith("@@#") || line.length > 1_500) continue

            val exception = line.startsWith("@@")
            val body = if (exception) line.substring(2) else line
            val dollar = body.lastIndexOf('$')
            val patternText = if (dollar >= 0) body.substring(0, dollar) else body
            val optionText = if (dollar >= 0) body.substring(dollar + 1) else ""
            if (patternText.isBlank() || optionText.split(',').any { it.trim().equals("badfilter", true) }) continue

            val options = parseOptions(optionText)
            val compiled = compilePattern(patternText, options.matchCase) ?: continue
            val hostKey = extractHostKey(patternText)
            val keywordKey = if (hostKey == null) extractKeywordKey(patternText) else null
            out.add(
                Rule(
                    id = id++,
                    exception = exception,
                    pattern = compiled,
                    hostKey = hostKey,
                    keywordKey = keywordKey,
                    includedTypes = options.includedTypes,
                    excludedTypes = options.excludedTypes,
                    thirdParty = options.thirdParty,
                    includedDomains = options.includedDomains,
                    excludedDomains = options.excludedDomains
                )
            )
        }
        return out
    }

    private data class ParsedOptions(
        val includedTypes: Set<ResourceType> = emptySet(),
        val excludedTypes: Set<ResourceType> = emptySet(),
        val thirdParty: Boolean? = null,
        val includedDomains: Set<String> = emptySet(),
        val excludedDomains: Set<String> = emptySet(),
        val matchCase: Boolean = false
    )

    private fun parseOptions(text: String): ParsedOptions {
        val included = LinkedHashSet<ResourceType>()
        val excluded = LinkedHashSet<ResourceType>()
        val includedDomains = LinkedHashSet<String>()
        val excludedDomains = LinkedHashSet<String>()
        var thirdParty: Boolean? = null
        var matchCase = false
        val typeMap = mapOf(
            "document" to ResourceType.DOCUMENT,
            "script" to ResourceType.SCRIPT,
            "image" to ResourceType.IMAGE,
            "stylesheet" to ResourceType.STYLESHEET,
            "xmlhttprequest" to ResourceType.XHR,
            "xhr" to ResourceType.XHR,
            "subdocument" to ResourceType.SUBDOCUMENT,
            "media" to ResourceType.MEDIA,
            "font" to ResourceType.FONT,
            "other" to ResourceType.OTHER,
            "object" to ResourceType.OTHER,
            "ping" to ResourceType.OTHER,
            "websocket" to ResourceType.OTHER
        )

        for (raw in text.split(',')) {
            val option = raw.trim().lowercase(Locale.ROOT)
            when {
                option == "third-party" || option == "3p" -> thirdParty = true
                option == "~third-party" || option == "~3p" -> thirdParty = false
                option == "match-case" -> matchCase = true
                option.startsWith("domain=") -> {
                    option.substringAfter('=').split('|').forEach { rawDomain ->
                        val domain = rawDomain.trim()
                        if (domain.isBlank()) return@forEach
                        if (domain.startsWith("~")) excludedDomains.add(domain.drop(1))
                        else includedDomains.add(domain)
                    }
                }
                option.startsWith("~") && typeMap.containsKey(option.drop(1)) -> excluded.add(typeMap.getValue(option.drop(1)))
                typeMap.containsKey(option) -> included.add(typeMap.getValue(option))
                // Options that alter response bodies or require scriptlet injection are deliberately ignored.
                else -> Unit
            }
        }
        return ParsedOptions(included, excluded, thirdParty, includedDomains, excludedDomains, matchCase)
    }

    private fun compilePattern(raw: String, matchCase: Boolean): Pattern? {
        val flags = if (matchCase) 0 else Pattern.CASE_INSENSITIVE
        if (raw.startsWith('/') && raw.endsWith('/') && raw.length > 2) {
            return runCatching { Pattern.compile(raw.substring(1, raw.length - 1), flags) }.getOrNull()
        }

        var source = raw
        val hostAnchor = source.startsWith("||")
        val startAnchor = !hostAnchor && source.startsWith('|')
        if (hostAnchor) source = source.substring(2) else if (startAnchor) source = source.substring(1)
        val endAnchor = source.endsWith('|')
        if (endAnchor) source = source.dropLast(1)

        val regex = StringBuilder()
        when {
            hostAnchor -> regex.append("^(?:https?:)?//(?:[^/?#]*\\.)?")
            startAnchor -> regex.append('^')
        }
        for (char in source) {
            when (char) {
                '*' -> regex.append(".*")
                '^' -> regex.append("(?:[^A-Za-z0-9_\\-.%]|$)")
                else -> {
                    if (char in "\\\\.[]{}()+-?$|") regex.append('\\')
                    regex.append(char)
                }
            }
        }
        if (endAnchor) regex.append('$')
        return runCatching { Pattern.compile(regex.toString(), flags) }.getOrNull()
    }

    private fun extractHostKey(raw: String): String? {
        if (!raw.startsWith("||")) return null
        val host = raw.substring(2).takeWhile { it != '/' && it != '^' && it != '|' && it != '*' }
            .trim().lowercase(Locale.ROOT).trim('.')
        if (host.length < 3 || !host.contains('.')) return null
        if (host.any { !(it.isLetterOrDigit() || it == '.' || it == '-') }) return null
        return host
    }

    private fun extractKeywordKey(raw: String): String? {
        val plain = raw.replace("||", "").replace("|", "").replace("*", " ")
        val tokens = Regex("[A-Za-z0-9]{3,}").findAll(plain).map { it.value.lowercase(Locale.ROOT) }
        return tokens.maxByOrNull { it.length }?.take(3)
    }

    private fun hostOf(value: String): String {
        return runCatching { URI(value).host?.lowercase(Locale.ROOT).orEmpty() }.getOrDefault("")
    }

}

private fun matchesDomain(host: String, domain: String): Boolean {
    val normalized = domain.removePrefix(".").lowercase(Locale.ROOT)
    return host == normalized || host.endsWith(".$normalized")
}

private val commonMultiLabelPublicSuffixes = setOf(
    "co.uk", "org.uk", "gov.uk", "ac.uk", "com.au", "net.au", "org.au",
    "co.nz", "com.br", "com.cn", "com.sg", "com.hk", "co.jp", "ne.jp",
    "or.jp", "com.tw", "co.kr", "co.in", "firm.in", "net.in", "org.in"
)

private fun registrableDomain(host: String): String {
    val normalized = host.trim('.').lowercase(Locale.ROOT)
    // IP literals are their own site; do not group addresses by their last octets.
    if (normalized.all { it.isDigit() || it == '.' } || normalized.contains(':')) return normalized
    val labels = normalized.split('.').filter { it.isNotBlank() }
    if (labels.size <= 2) return labels.joinToString(".")
    val publicSuffix = labels.takeLast(2).joinToString(".")
    val labelCount = if (publicSuffix in commonMultiLabelPublicSuffixes) 3 else 2
    return labels.takeLast(labelCount).joinToString(".")
}

private fun sameSite(firstHost: String, secondHost: String): Boolean {
    if (firstHost.isBlank() || secondHost.isBlank()) return false
    return registrableDomain(firstHost) == registrableDomain(secondHost)
}
