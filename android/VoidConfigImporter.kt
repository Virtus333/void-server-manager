package de.voidmessenger.app.config

import org.json.JSONArray
import org.json.JSONObject

data class IceServerConfig(val urls: List<String>, val username: String? = null, val credential: String? = null)
data class VpnOverlayConfig(val enabled: Boolean, val endpoint: String)
data class VoidServerConfig(val signalingUrl: String, val iceServers: List<IceServerConfig>, val vpnOverlay: VpnOverlayConfig)

object VoidConfigImporter {
    fun fromJson(jsonText: String): VoidServerConfig {
        val root = JSONObject(jsonText)
        val arr: JSONArray = root.optJSONArray("iceServers") ?: JSONArray()
        val ice = buildList {
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val u = o.optJSONArray("urls") ?: JSONArray()
                add(
                    IceServerConfig(
                        urls = List(u.length()) { idx -> u.getString(idx) },
                        username = o.optString("username").takeIf { it.isNotBlank() },
                        credential = o.optString("credential").takeIf { it.isNotBlank() }
                    )
                )
            }
        }
        val vpn = root.optJSONObject("vpnOverlay")
        return VoidServerConfig(
            signalingUrl = root.optString("signalingUrl", ""),
            iceServers = ice,
            vpnOverlay = VpnOverlayConfig(vpn?.optBoolean("enabled", false) ?: false, vpn?.optString("endpoint", "") ?: "")
        )
    }
}
