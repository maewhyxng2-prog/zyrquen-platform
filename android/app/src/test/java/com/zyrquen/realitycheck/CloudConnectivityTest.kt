package com.zyrquen.realitycheck

import java.io.IOException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertThrows
import org.junit.Test

class CloudConnectivityTest {
    @Test
    fun unreachableCloudApiFailsClosed() {
        // Port 1 on loopback is expected to refuse connections. HTTPS satisfies
        // ApiFactory's URL scheme validation so this exercises the real OkHttp call.
        val api = ApiFactory.create("https://127.0.0.1:1/") { null }

        assertThrows(IOException::class.java) {
            runBlocking {
                api.livez()
            }
        }
    }
}
