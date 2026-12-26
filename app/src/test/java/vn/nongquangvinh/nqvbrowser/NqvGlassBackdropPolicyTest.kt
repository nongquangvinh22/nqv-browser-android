package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NqvGlassBackdropPolicyTest {
    @Test
    fun capablePhysicalRendererRetainsTheFullGeminiGlassBlur() {
        assertEquals(
            "blur(40px) saturate(1.8)",
            NqvGlassBackdropPolicy.cssFilter(nativeBackdropSupported = true)
        )
    }

    @Test
    fun softwareOrEmulatedRendererKeepsTranslucentGlassWithoutCssBackdropBlur() {
        assertEquals(
            "none",
            NqvGlassBackdropPolicy.cssFilter(nativeBackdropSupported = false)
        )
    }

    @Test
    fun alwaysBlurMutationIsRejectedByRendererMatrix() {
        fun violations(candidate: (Boolean) -> String): List<String> = buildList {
            if (candidate(true) != NqvGlassBackdropPolicy.NATIVE_BACKDROP_FILTER) {
                add("native-renderer-lost-full-glass-blur")
            }
            if (candidate(false) != NqvGlassBackdropPolicy.FALLBACK_BACKDROP_FILTER) {
                add("software-renderer-still-blurs-backdrop")
            }
        }
        val alwaysBlur: (Boolean) -> String = {
            NqvGlassBackdropPolicy.NATIVE_BACKDROP_FILTER
        }
        assertTrue(violations(alwaysBlur).contains("software-renderer-still-blurs-backdrop"))
    }
}
