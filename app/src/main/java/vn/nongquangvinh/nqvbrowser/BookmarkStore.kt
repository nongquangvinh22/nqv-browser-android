package vn.nongquangvinh.nqvbrowser

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

/**
 * Bookmark storage shared safely by the regular and private Android processes.
 * Saving a bookmark from a private tab is an explicit persistent user action.
 */
internal object BookmarkStore {
    private const val DATABASE_NAME = "nqv_bookmarks.db"
    private const val DATABASE_VERSION = 1
    private const val TABLE = "bookmarks"

    private class Helper(context: Context) : SQLiteOpenHelper(
        context.applicationContext,
        DATABASE_NAME,
        null,
        DATABASE_VERSION
    ) {
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL(
                """CREATE TABLE $TABLE (
                    url TEXT PRIMARY KEY NOT NULL,
                    title TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )""".trimIndent()
            )
            db.execSQL("CREATE INDEX idx_bookmarks_created ON $TABLE(created_at DESC)")
        }

        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
            // Keep existing user data. Future schema upgrades must be additive.
        }
    }

    fun all(context: Context): MutableList<SavedPage> {
        val result = mutableListOf<SavedPage>()
        Helper(context).use { helper ->
            helper.readableDatabase.rawQuery(
                "SELECT title, url, created_at FROM $TABLE ORDER BY created_at DESC",
                null
            ).use { cursor ->
                while (cursor.moveToNext()) {
                    result += SavedPage(cursor.getString(0), cursor.getString(1), cursor.getLong(2))
                }
            }
        }
        return result
    }

    fun contains(context: Context, url: String): Boolean {
        Helper(context).use { helper ->
            helper.readableDatabase.rawQuery(
                "SELECT 1 FROM $TABLE WHERE url = ? LIMIT 1",
                arrayOf(url)
            ).use { cursor -> return cursor.moveToFirst() }
        }
    }

    fun save(context: Context, title: String, url: String) {
        if (!url.startsWith("http://") && !url.startsWith("https://")) return
        Helper(context).use { helper ->
            val values = ContentValues().apply {
                put("url", url)
                put("title", title.ifBlank { url })
                put("created_at", System.currentTimeMillis())
            }
            helper.writableDatabase.insertWithOnConflict(TABLE, null, values, SQLiteDatabase.CONFLICT_REPLACE)
        }
    }

    fun remove(context: Context, url: String) {
        Helper(context).use { helper ->
            helper.writableDatabase.delete(TABLE, "url = ?", arrayOf(url))
        }
    }
}
