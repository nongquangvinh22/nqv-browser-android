package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UserScriptEngineTest {
    @Test
    fun catalogHasUniqueInstalledIdsAndRunnableScripts() {
        val ids = UserScriptEngine.catalog.map { it.id }
        assertEquals(ids.size, ids.toSet().size)
        assertTrue(ids.containsAll(listOf("reader-clean", "night-view", "reduce-motion")))
        UserScriptEngine.catalog.forEach { tool ->
            assertTrue(tool.name.isNotBlank())
            assertTrue(tool.description.isNotBlank())
            assertTrue(tool.javascript.contains("NQV_USERSCRIPT_EXECUTED|"))
            assertFalse(tool.javascript.contains("eval("))
        }
    }
}
