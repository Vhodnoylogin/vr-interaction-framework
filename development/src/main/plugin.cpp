// Only the public SDK headers are input. No VRIK/private engine source or hooks.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <Windows.h>
#include <cstdint>
#include <cstddef>
#include "common/ITypes.h"
#include "skse64/PluginAPI.h"
#include "skse64_common/skse_version.h"
#include "package.h"
#include "configuration.h"
#include "instances.h"
#include "instance_configuration.h"
#include "runtime.h"
#include "runtime_saved.h"
#if defined(BODY_SLOTS_PLAYER)
#include "player/service.h"
#include "player/backend.h"
#include "player/native_grip.h"
#include "skse64/openvr_1_0_12.h"
#include "validation.h"
#endif
#if defined(BODY_SLOTS_WITH_GAME_ADAPTER)
#include "game_adapter.h"
#endif
#include <algorithm>
#include <array>
#include <cstring>
#include <fstream>
#include <mutex>
#include <memory>
#include <vector>

extern "C" const body_slots::Api* BS_CALL BodySlots_QueryInterface(std::uint32_t, std::uint32_t) noexcept;
extern "C" __declspec(dllexport) body_slots::Status BS_CALL BodySlots_LoadPackage(const wchar_t* path, std::uint64_t* client) noexcept {
    try {
        if (!path || !client || !path[0]) return body_slots::Status::InvalidArgument;
        auto package = std::make_unique<body_slots::detail::Package>(); std::string diagnostic;
        const auto status = body_slots::detail::ReadPackage(std::filesystem::path(path), *package, diagnostic);
        if (status != body_slots::Status::Ok) return status;
        const auto* api = BodySlots_QueryInterface(body_slots::kApiVersion, sizeof(body_slots::Api));
        return api ? body_slots::detail::PublishPackage(*api, *package, client) : body_slots::Status::Unavailable;
    } catch (...) { return body_slots::Status::InternalError; }
}
namespace {
constexpr const char* kPluginName = "BodySlots"; // retained SKSE messaging/save compatibility identity
constexpr UInt32 kSerializationId = 0x534C5342; // BSLS
constexpr UInt32 kConfigurationRecord = 0x46435342; // BSCF
constexpr UInt32 kInstanceConfigurationRecord = 0x49435342; // BSCI
constexpr UInt32 kRuntimeConfigurationRecord = 0x54525342; // BSRT
#if defined(BODY_SLOTS_PLAYER)
constexpr UInt32 kPlayerRecord = 0x4C505342; // BSPL
#endif
struct PluginState {
    std::mutex mutex;
    bool loaded = false, packagesLoaded = false;
    PluginHandle handle = static_cast<PluginHandle>(kPluginHandle_Invalid);
    std::filesystem::path packages;
    std::array<std::uint64_t, 64> packageTokens{};
    std::uint32_t packageCount = 0;
};
PluginState& State() { static PluginState state; return state; }
std::filesystem::path Host() {
    std::array<wchar_t, 32768> buffer{};
    const auto length = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
    if (!length || length >= buffer.size()) return {};
    return std::filesystem::path(buffer.data());
}
bool Compatible(const SKSEInterface* skse) {
    return skse && !skse->isEditor && skse->runtimeVersion == RUNTIME_VR_VERSION_1_4_15 &&
        skse->skseVersion >= PACKED_SKSE_VERSION && _wcsicmp(Host().filename().c_str(), L"SkyrimVR.exe") == 0;
}
void Log(const std::filesystem::path& directory, const std::string& message) noexcept {
    try {
        OutputDebugStringA(("VR Interaction Framework: " + message + "\n").c_str());
        // Do not create directories or touch Skyrim files before the PostLoad phase.
        std::ofstream stream(directory / "BodySlots.log", std::ios::app);
        if (stream) stream << message << '\n';
    } catch (...) {}
}
bool BeginSaveScope(body_slots::InstanceView* committed = nullptr, bool revert = false) noexcept {
#if defined(BODY_SLOTS_PLAYER)
    body_slots::player::reset();
#endif
#if defined(BODY_SLOTS_WITH_GAME_ADAPTER)
    body_slots::game::Reset(revert);
#endif
    body_slots::detail::InvalidateRuntime();
    const auto status = body_slots::detail::ResetSaveScope(committed);
    if (status != body_slots::Status::Ok) Log(State().packages, "save scope reset failed");
    return status == body_slots::Status::Ok;
}
void OnRevert(SKSESerializationInterface*) noexcept {
#if defined(BODY_SLOTS_PLAYER)
    Log(State().packages, "serialization revert");
    BeginSaveScope(nullptr, true);
#else
    BeginSaveScope();
#endif
}
void OnSave(SKSESerializationInterface* serialization) noexcept {
    try {
        if (!serialization || !serialization->WriteRecord) return;
        std::vector<std::uint8_t> definitions, instances, runtime; bool hasInstances = false, hasRuntime = false;
        const auto status = body_slots::detail::SaveConfigurationBatch(definitions, instances, hasInstances, runtime, hasRuntime);
        if (status != body_slots::Status::Ok) { Log(State().packages, "customization batch encoding failed"); return; }
#if defined(BODY_SLOTS_PLAYER)
        const auto bindings = body_slots::player::save();
        if (!bindings.empty() && !serialization->WriteRecord(kPlayerRecord, 1, bindings.data(),
            static_cast<UInt32>(bindings.size() * sizeof(body_slots::player::SavedBinding)))) {
            Log(State().packages, "player binding save failed"); return;
        }
#endif
        // BSCI requires its BSCF partner on load. Writing it first makes a failed
        // second write reject the incomplete batch; already-written IO is not rolled back.
        if (hasRuntime && !serialization->WriteRecord(kRuntimeConfigurationRecord,
            body_slots::detail::kRuntimeCustomizationSaveVersion, runtime.data(), static_cast<UInt32>(runtime.size()))) {
            Log(State().packages, "runtime customization save failed"); return;
        }
        if (hasInstances && !serialization->WriteRecord(kInstanceConfigurationRecord,
            body_slots::detail::kInstanceCustomizationSaveVersion, instances.data(), static_cast<UInt32>(instances.size()))) {
            Log(State().packages, "instance customization save failed"); return;
        }
        if (!serialization->WriteRecord(kConfigurationRecord, body_slots::detail::kCustomizationSaveVersion,
            definitions.data(), static_cast<UInt32>(definitions.size()))) Log(State().packages, "definition customization save failed");
    } catch (...) { Log(State().packages, "customization save internal error"); }
}
void OnLoad(SKSESerializationInterface* serialization) noexcept {
    // End the previous save's state even when the next cosave is empty or malformed.
    // All records are staged before the single validated registry commit below.
    body_slots::InstanceView loadView{};
    if (!BeginSaveScope(&loadView)) return;
    try {
        if (!serialization || !serialization->GetNextRecordInfo || !serialization->ReadRecordData) return;
        std::vector<std::uint8_t> definitions, instances, runtime; bool seenDefinitions = false, seenInstances = false, seenRuntime = false;
        UInt32 type = 0, version = 0, length = 0;
#if defined(BODY_SLOTS_PLAYER)
        using Binding = body_slots::player::SavedBinding;
        std::vector<Binding> bindings;
#endif
        while (serialization->GetNextRecordInfo(&type, &version, &length)) {
#if defined(BODY_SLOTS_PLAYER)
            if (type == kPlayerRecord) {
                if (!bindings.empty() || version != 1 || !length || length % sizeof(Binding) || length > 48 * sizeof(Binding)) return;
                bindings.resize(length / sizeof(Binding));
                if (serialization->ReadRecordData(bindings.data(), length) != length) return;
                for (auto& row : bindings) {
                    if (!row.base || !body_slots::detail::ValidString(row.key, sizeof(row.key), true) ||
                        std::count_if(bindings.begin(), bindings.end(), [&](const Binding& b) {
                            return !std::memcmp(row.key, b.key, sizeof(row.key));
                        }) != 1) return;
                    UInt32 resolved{};
                    row.base = serialization->ResolveFormId && serialization->ResolveFormId(row.base, &resolved) ? resolved : 0;
                }
                continue;
            }
#endif
            std::vector<std::uint8_t>* candidate = nullptr;
            if (type == kConfigurationRecord && !seenDefinitions && version == body_slots::detail::kCustomizationSaveVersion
                && length >= body_slots::detail::kCustomizationSaveHeaderBytes && length <= body_slots::detail::kMaxCustomizationSaveBytes) {
                seenDefinitions = true; candidate = &definitions;
            } else if (type == kInstanceConfigurationRecord && !seenInstances && version == body_slots::detail::kInstanceCustomizationSaveVersion
                && length >= body_slots::detail::kInstanceCustomizationSaveHeaderBytes && length <= body_slots::detail::kMaxInstanceCustomizationSaveBytes) {
                seenInstances = true; candidate = &instances;
            } else if (type == kRuntimeConfigurationRecord && !seenRuntime && (version >= 1 && version <= body_slots::detail::kRuntimeCustomizationSaveVersion)
                && length >= 16 && length <= body_slots::detail::kMaxRuntimeCustomizationSaveBytes) {
                seenRuntime = true; candidate = &runtime;
            } else { Log(State().packages, "customization load rejected duplicate/unknown/unbounded record batch"); return; }
            candidate->resize(length);
            if (serialization->ReadRecordData(candidate->data(), length) != length) {
                Log(State().packages, "customization load rejected truncated record"); return;
            }
        }
        if ((seenInstances || seenRuntime) && !seenDefinitions) { Log(State().packages, "customization load missing BSCF partner"); return; }
        if (seenRuntime) {
            const auto resolver = [](std::uint32_t oldId, std::uint32_t* out, void* context) -> bool {
                auto* api = static_cast<SKSESerializationInterface*>(context);
                UInt32 resolved = 0;
                if (!api->ResolveFormId || !api->ResolveFormId(oldId, &resolved)) return false;
                *out = static_cast<std::uint32_t>(resolved); return true;
            };
            if (body_slots::detail::RemapRuntimeCustomizationForms(runtime, resolver, serialization) != body_slots::Status::Ok) {
                Log(State().packages, "runtime customization form remap failed; no batch applied"); return;
            }
        }
        if (seenDefinitions && body_slots::detail::LoadConfigurationBatch(&definitions, seenInstances ? &instances : nullptr, seenRuntime ? &runtime : nullptr,
            loadView.saveGeneration, loadView.viewRevision) != body_slots::Status::Ok) {
            Log(State().packages, "customization load rejected invalid/stale batch; no prefix was applied");
            return;
        }
#if defined(BODY_SLOTS_PLAYER)
        if (seenDefinitions) body_slots::player::restore(bindings);
#endif
    } catch (...) { Log(State().packages, "customization load internal error; author defaults remain effective"); }
}
void OnMessage(SKSEMessagingInterface::Message* message) noexcept {
    try {
        if (!message || !message->sender || std::strcmp(message->sender, "SKSE")) return;
#if defined(BODY_SLOTS_WITH_GAME_ADAPTER)
        if (message->type == SKSEMessagingInterface::kMessage_PostPostLoad) {
            body_slots::game::Connect(); return;
        }
#if defined(BODY_SLOTS_STOCK_HIGGS)
        if (message->type == SKSEMessagingInterface::kMessage_DataLoaded) {
            body_slots::game::OnStockDataLoaded();
#if defined(BODY_SLOTS_PLAYER)
            body_slots::player::start();
#endif
            return;
        }
#endif
        if (message->type == SKSEMessagingInterface::kMessage_PostLoadGame) {
            // SKSE VR passes the boolean value in the pointer itself, with length one.
            body_slots::game::SetWorldPlayable(message->dataLen == 1 && reinterpret_cast<std::uintptr_t>(message->data) == 1);
            return;
        }
#endif
        if (message->type == SKSEMessagingInterface::kMessage_PreLoadGame || message->type == SKSEMessagingInterface::kMessage_NewGame) {
            if (!BeginSaveScope()) return;
#if defined(BODY_SLOTS_WITH_GAME_ADAPTER)
            if (message->type == SKSEMessagingInterface::kMessage_NewGame)
                body_slots::game::SetWorldPlayable(true);
#endif
            return;
        }
        if (message->type != SKSEMessagingInterface::kMessage_PostLoad) return;
        auto& state = State(); std::lock_guard<std::mutex> lock(state.mutex);
        if (!state.loaded || state.packagesLoaded) return;
        state.packagesLoaded = true;
#if defined(BODY_SLOTS_PLAYER)
        // A wildcard listener only covers plugins SKSEVR knows about at
        // registration. All are now loaded, ahead of PCVR's second offer.
        body_slots::player::backend::listenForClaims();
#endif
        Log(state.packages, "VR Interaction Framework initialized (BodySlots compatibility identity)");
        const auto* api = BodySlots_QueryInterface(body_slots::kApiVersion, sizeof(body_slots::Api));
        if (!api) { Log(state.packages, "registry interface unavailable"); return; }
        std::error_code ec;
        if (!std::filesystem::is_directory(state.packages, ec)) {
            Log(state.packages, "package directory unavailable; no authored definitions loaded"); return;
        }
        std::vector<std::filesystem::path> paths;
        // Bound scanning as well as provider/file sizes. Extra packages remain unavailable.
        for (std::filesystem::directory_iterator it(state.packages, ec), end; !ec && it != end; it.increment(ec)) {
            if (it->is_regular_file(ec) && it->path().extension() == L".bslots") {
                if (paths.size() == 64) { Log(state.packages, "package-file limit exceeded; refusing directory batch"); return; }
                paths.push_back(it->path());
            }
        }
        if (ec) { Log(state.packages, "cannot enumerate packages; refusing directory batch"); return; }
        std::sort(paths.begin(), paths.end());
        for (const auto& path : paths) {
            auto package = std::make_unique<body_slots::detail::Package>(); std::string diagnostic;
            auto status = body_slots::detail::ReadPackage(path, *package, diagnostic);
            std::uint64_t token = 0;
            if (status == body_slots::Status::Ok) status = body_slots::detail::PublishPackage(*api, *package, &token);
            if (status == body_slots::Status::Ok) {
                state.packageTokens[state.packageCount++] = token;
                Log(state.packages, path.filename().string() + ": published " + std::to_string(package->count) + " definitions");
            } else Log(state.packages, path.filename().string() + ": unavailable status=" +
                std::to_string(static_cast<std::uint32_t>(status)) + " " + diagnostic);
        }
    } catch (...) {
        try { Log(State().packages, "package load failed with internal error"); } catch (...) {}
    }
}
} // namespace

#if defined(BODY_SLOTS_PLAYER)
namespace {
void FilterSlotButtons(std::uint32_t index, vr_src::VRControllerState001_t* input,
                    std::uint32_t size, bool& enabled) noexcept {
    if (!enabled || !input || size != sizeof(*input) || index >= vr_src::k_unMaxTrackedDeviceCount) return;
    const auto gripBit = vr_src::ButtonMaskFromId(vr_src::k_EButton_Grip);
    const auto triggerBit = vr_src::ButtonMaskFromId(vr_src::k_EButton_SteamVR_Trigger);
    if (!(input->ulButtonPressed & (gripBit | triggerBit))) return;
    const auto ms = body_slots::player::NativeButton::now();
    for (const auto& hand : body_slots::player::nativeGrip)
        if (hand.consumes(index,ms)) input->ulButtonPressed &= ~gripBit;
    for (const auto& hand : body_slots::player::nativeTrigger)
        if (hand.consumes(index,ms)) input->ulButtonPressed &= ~triggerBit;
}
}
#endif
extern "C" __declspec(dllexport) bool SKSEPlugin_Query(const SKSEInterface* skse, PluginInfo* info) noexcept {
    if (!info) return false;
    info->infoVersion = PluginInfo::kInfoVersion; info->name = kPluginName;
#if defined(BODY_SLOTS_PLAYER)
    info->version = 4;
#else
    info->version = 3;
#endif
    try { return Compatible(skse); } catch (...) { return false; }
}
extern "C" __declspec(dllexport) bool SKSEPlugin_Load(const SKSEInterface* skse) noexcept {
    try {
        if (!Compatible(skse) || !skse->QueryInterface || !skse->GetPluginHandle) return false;
        const auto* messaging = static_cast<SKSEMessagingInterface*>(skse->QueryInterface(kInterface_Messaging));
        if (!messaging || messaging->interfaceVersion < SKSEMessagingInterface::kInterfaceVersion || !messaging->RegisterListener) return false;
        const auto* serialization = static_cast<SKSESerializationInterface*>(skse->QueryInterface(kInterface_Serialization));
        if (!serialization || serialization->version < SKSESerializationInterface::kVersion || !serialization->SetUniqueID ||
            !serialization->SetRevertCallback || !serialization->SetSaveCallback || !serialization->SetLoadCallback ||
            !serialization->WriteRecord || !serialization->GetNextRecordInfo || !serialization->ReadRecordData) return false;
        auto& state = State(); std::lock_guard<std::mutex> lock(state.mutex);
        if (state.loaded) return false;
        const auto handle = skse->GetPluginHandle(); if (handle == kPluginHandle_Invalid) return false;
        const auto directory = Host().parent_path() / L"Data" / L"SKSE" / L"Plugins" / L"BodySlots";
        if (!messaging->RegisterListener(handle, "SKSE", OnMessage)) return false;
        serialization->SetUniqueID(handle, kSerializationId);
        serialization->SetRevertCallback(handle, OnRevert);
        serialization->SetSaveCallback(handle, OnSave);
        serialization->SetLoadCallback(handle, OnLoad);
        state.handle = handle; state.packages = directory; state.loaded = true;
#if defined(BODY_SLOTS_WITH_GAME_ADAPTER)
        body_slots::game::Initialize(skse);
#endif
#if defined(BODY_SLOTS_PLAYER)
        // Let the public provider callbacks inspect the untouched button first.
        auto* vr = static_cast<const SKSEVRInterface*>(skse->QueryInterface(kInterface_VR));
        if (vr && vr->interfaceVersion == SKSEVRInterface::kInterfaceVersion &&
            vr->openvrSourceVersion == SKSEVRInterface::kOpenVRSourceVersion && vr->RegisterForControllerState) {
            vr->RegisterForControllerState(handle, INT32_MAX, FilterSlotButtons);
            Log(directory, "SKSE VR slot button filter registered");
        } else Log(directory, "SKSE VR controller callbacks unavailable");
#endif
        return true;
    } catch (...) { return false; }
}
