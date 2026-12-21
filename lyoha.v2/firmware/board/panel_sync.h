#pragma once

#include <esp_random.h>
#include <cJSON.h>
#include <http.h>
#include <psa/crypto.h>
#include "panel.h"
#include "panel_seed.h"

namespace panel {
class Sync {
    psa_key_id_t key_ = 0;

    bool Init(const std::string& uuid) {
        if (key_)
            return true;
        if (uuid.empty() || psa_crypto_init() != PSA_SUCCESS)
            return false;
        const auto id = kPanelSeed + uuid;
        uint8_t digest[32];
        size_t count = 0;
        if (psa_hash_compute(PSA_ALG_SHA_256, reinterpret_cast<const uint8_t*>(id.data()),
                             id.size(), digest, sizeof(digest), &count) != PSA_SUCCESS ||
            count != sizeof(digest))
            return false;
        psa_key_attributes_t attr = PSA_KEY_ATTRIBUTES_INIT;
        psa_set_key_type(&attr, PSA_KEY_TYPE_AES);
        psa_set_key_bits(&attr, 256);
        psa_set_key_usage_flags(&attr, PSA_KEY_USAGE_ENCRYPT | PSA_KEY_USAGE_DECRYPT);
        psa_set_key_algorithm(&attr, PSA_ALG_GCM);
        return psa_import_key(&attr, digest, count, &key_) == PSA_SUCCESS;
    }

    static bool Rows(cJSON* root, const char* name, std::vector<std::string>& rows) {
        auto* items = cJSON_GetObjectItemCaseSensitive(root, name);
        if (!cJSON_IsArray(items) || cJSON_GetArraySize(items) > 61)
            return false;
        cJSON* item;
        cJSON_ArrayForEach (item, items) {
            if (!cJSON_IsString(item))
                return false;
            rows.emplace_back(item->valuestring);
        }
        return true;
    }

public:
    bool Fetch(Http& http, const std::string& url, const std::string& uuid, Snapshot& result) {
        if (!Init(uuid))
            return false;
        uint8_t req[36];
        esp_fill_random(req, 12);
        size_t len = 0;
        if (psa_aead_encrypt(key_, PSA_ALG_GCM, req, 12, nullptr, 0,
                             reinterpret_cast<const uint8_t*>("panel-v1"), 8, req + 12,
                             sizeof(req) - 12, &len) != PSA_SUCCESS ||
            len != 24)
            return false;
        http.SetTimeout(6000);
        http.SetHeader("Content-Type", "application/octet-stream");
        http.SetHeader("X-Lyoha-Panel", "1");
        http.SetContent(std::string(reinterpret_cast<char*>(req), sizeof(req)));
        if (!http.Open("POST", url))
            return false;
        auto status = http.GetStatusCode();
        if (!status || *status != 200)
            return false;
        size_t length = http.GetBodyLength();
        if (length <= 28 || length > 49152)
            return false;
        auto body = http.ReadAll();
        http.Close();
        if (body.size() != length)
            return false;
        const auto* data = reinterpret_cast<const uint8_t*>(body.data());
        std::string json(length, '\0');
        if (psa_aead_decrypt(key_, PSA_ALG_GCM, data, 12, req, 12, data + 12, length - 12,
                             reinterpret_cast<uint8_t*>(json.data()), json.size(),
                             &len) != PSA_SUCCESS)
            return false;
        auto* root = cJSON_ParseWithLength(json.data(), len);
        auto* focus = cJSON_GetObjectItemCaseSensitive(root, "focus");
        bool valid = cJSON_IsString(focus) && Rows(root, "tasks", result.tasks) &&
                     Rows(root, "movies", result.movies);
        if (valid)
            result.focus = focus->valuestring;
        cJSON_Delete(root);
        return valid;
    }
};
}  // namespace panel
