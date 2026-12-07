package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AdBlockEngineTest {
    @Test
    fun blocksThirdPartyHostAnchoredAds() {
        val engine = AdBlockEngine()
        engine.replaceWithLines(sequenceOf("||ads.example.net^\$script,third-party"))

        assertTrue(
            engine.shouldBlock(
                "https://ads.example.net/banner.js",
                "https://news.example.org/article",
                AdBlockEngine.ResourceType.SCRIPT
            )
        )
    }

    @Test
    fun doesNotBlockFirstPartyWhenRuleRequiresThirdParty() {
        val engine = AdBlockEngine()
        engine.replaceWithLines(sequenceOf("||cdn.example.com^\$third-party"))

        assertFalse(
            engine.shouldBlock(
                "https://cdn.example.com/app.js",
                "https://www.example.com/",
                AdBlockEngine.ResourceType.SCRIPT
            )
        )
    }

    @Test
    fun treatsDifferentSubdomainsAsFirstPartyButDifferentSitesAsThirdParty() {
        val engine = AdBlockEngine()
        engine.replaceWithLines(sequenceOf("||cdn.example.com^\$third-party"))

        assertFalse(
            engine.shouldBlock(
                "https://cdn.example.com/app.js",
                "https://www.example.com/",
                AdBlockEngine.ResourceType.SCRIPT
            )
        )
        assertTrue(
            engine.shouldBlock(
                "https://cdn.example.com/app.js",
                "https://example.org/",
                AdBlockEngine.ResourceType.SCRIPT
            )
        )
    }

    @Test
    fun exceptionRuleOverridesBlockingRule() {
        val engine = AdBlockEngine()
        engine.replaceWithLines(sequenceOf(
            "||static.example.net^\$image",
            "@@||static.example.net/logo.png\$image"
        ))

        assertFalse(
            engine.shouldBlock(
                "https://static.example.net/logo.png",
                "https://publisher.test/",
                AdBlockEngine.ResourceType.IMAGE
            )
        )
        assertTrue(
            engine.shouldBlock(
                "https://static.example.net/ad-banner.jpg",
                "https://publisher.test/",
                AdBlockEngine.ResourceType.IMAGE
            )
        )
    }

    @Test
    fun honorsDomainAndResourceTypeOptions() {
        val engine = AdBlockEngine()
        engine.replaceWithLines(sequenceOf("||metrics.example.net^\$script,domain=publisher.test"))

        assertTrue(
            engine.shouldBlock(
                "https://metrics.example.net/pixel.js",
                "https://www.publisher.test/story",
                AdBlockEngine.ResourceType.SCRIPT
            )
        )
        assertFalse(
            engine.shouldBlock(
                "https://metrics.example.net/pixel.png",
                "https://www.publisher.test/story",
                AdBlockEngine.ResourceType.IMAGE
            )
        )
        assertFalse(
            engine.shouldBlock(
                "https://metrics.example.net/pixel.js",
                "https://other.test/story",
                AdBlockEngine.ResourceType.SCRIPT
            )
        )
    }

    @Test
    fun ignoresMainFrameRequests() {
        val engine = AdBlockEngine()
        engine.replaceWithLines(sequenceOf("||blocked.example^"))
        assertFalse(
            engine.shouldBlock(
                "https://blocked.example/",
                "https://publisher.test/",
                AdBlockEngine.ResourceType.DOCUMENT,
                isMainFrame = true
            )
        )
    }
}
