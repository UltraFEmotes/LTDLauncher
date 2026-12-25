// nnswitch2_win.cpp: finds and connects Switch 2 controllers through Windows' own Bluetooth LE interface (WinRT, Windows 10
// 1803 or newer). One thread listens for controllers; every connected one gets a thread of its own, so a slow one never
// stops the others. The protocol is nnswitch2.c's.
#if defined(_WIN32)
#include <windows.h>
#include <stdio.h>
#include <roapi.h>
#include <robuffer.h>
#include <wrl.h>
#include <wrl/wrappers/corewrappers.h>
#include <windows.foundation.h>
#include <windows.foundation.collections.h>
#include <windows.storage.streams.h>
#include <windows.security.cryptography.h>
#include <windows.devices.bluetooth.h>
#include <windows.devices.bluetooth.advertisement.h>
#include <windows.devices.bluetooth.genericattributeprofile.h>
#include "nnswitch2.h"

using namespace Microsoft::WRL;
using namespace Microsoft::WRL::Wrappers;
using namespace ABI::Windows::Foundation;
using namespace ABI::Windows::Foundation::Collections;
using namespace ABI::Windows::Devices::Bluetooth;
using namespace ABI::Windows::Devices::Bluetooth::Advertisement;
using namespace ABI::Windows::Devices::Bluetooth::GenericAttributeProfile;
using ABI::Windows::Security::Cryptography::ICryptographicBufferStatics;
using ABI::Windows::Storage::Streams::IBuffer;

static const GUID U_INPUT = {0xAB7DE9BE, 0x89FE, 0x49AD, {0x82, 0x8F, 0x11, 0x8F, 0x09, 0xDF, 0x7F, 0xD2}}, U_RATE = {0x679D5510, 0x5A24, 0x4DEE, {0x95, 0x57, 0x95, 0xDF, 0x80, 0x48, 0x6E, 0xCB}},
    U_CMD = {0x649D4AC9, 0x8EB7, 0x4E6C, {0xAF, 0x44, 0x1E, 0xA5, 0x4F, 0xE5, 0xF0, 0x05}}, U_REPLY = {0xC765A961, 0xD9D8, 0x4D36, {0xA2, 0x0A, 0x53, 0x15, 0xB1, 0x11, 0x83, 0x6A}},
    U_RUMBLE_PRO = {0xCC483F51, 0x9258, 0x427D, {0xA9, 0x39, 0x63, 0x0C, 0x31, 0xF7, 0x2B, 0x05}}, U_RUMBLE_R = {0xFA19B0FB, 0xCD1F, 0x46A7, {0x84, 0xA1, 0xBB, 0xB0, 0x9E, 0x00, 0xC1, 0x49}},
    U_RUMBLE_L = {0x289326CB, 0xA471, 0x485D, {0xA8, 0xF4, 0x24, 0x0C, 0x14, 0xF1, 0x82, 0x41}};

struct Conn {                                    // what a connected controller needs from Windows
    ComPtr<IBluetoothLEDevice> dev; ComPtr<IInspectable> fast; ComPtr<IGattCharacteristic> input, cmd, reply, rumble; EventRegistrationToken tDev, tIn, tRep; ComPtr<IVectorView<GattDeviceService *>> services;
};
static struct { volatile LONG used; S2Link link; Conn conn; } g_slot[S2_MAX];
static struct { uint64_t addr; int pid, pairing; ULONGLONG until; } g_seen[16];      // found by the listener, not yet connected (until = not before)
static SRWLOCK g_seen_lock = SRWLOCK_INIT;
static uint8_t g_host[6];
static volatile LONG g_stop;                     // the program ends: no new connections
static ComPtr<ICryptographicBufferStatics> g_buf;

template <class T> static HRESULT wait_for(IAsyncOperation<T> *op, DWORD ms) {      // these threads have nothing else to do
    ComPtr<IAsyncInfo> info; AsyncStatus s = AsyncStatus::Started; HRESULT h = op->QueryInterface(IID_PPV_ARGS(&info));
    for (DWORD t = 0; SUCCEEDED(h); t += 4) { info->get_Status(&s); if (s != AsyncStatus::Started) break; if (t >= ms) { info->Cancel(); return HRESULT_FROM_WIN32(ERROR_TIMEOUT); } Sleep(4); }
    if (SUCCEEDED(h) && s != AsyncStatus::Completed) { HRESULT e = E_FAIL; info->get_ErrorCode(&e); return FAILED(e) ? e : E_FAIL; }
    return h;
}
static ComPtr<IBuffer> buffer(const uint8_t *d, int n) { ComPtr<IBuffer> b; if (g_buf) g_buf->CreateFromByteArray((UINT32)n, const_cast<BYTE *>(d), &b); return b; }
static int bytes(IBuffer *b, uint8_t *o, int cap) {
    ComPtr<Windows::Storage::Streams::IBufferByteAccess> a; UINT32 n = 0; byte *p = nullptr;
    if (!b || FAILED(b->QueryInterface(IID_PPV_ARGS(&a))) || FAILED(b->get_Length(&n)) || FAILED(a->Buffer(&p))) return 0;
    if ((int)n > cap) n = (UINT32)cap;
    memcpy(o, p, n); return (int)n;
}
static int write_to(IGattCharacteristic *c, const uint8_t *d, int n) {
    ComPtr<IAsyncOperation<GattCommunicationStatus>> op; ComPtr<IBuffer> b = buffer(d, n);
    if (!c || !b || FAILED(c->WriteValueWithOptionAsync(b.Get(), GattWriteOption_WriteWithoutResponse, &op)) || FAILED(wait_for(op.Get(), 1000))) return 0;
    GattCommunicationStatus s = GattCommunicationStatus_Unreachable; op->GetResults(&s); return s == GattCommunicationStatus_Success;
}
static int notify_on(IGattCharacteristic *c) {
    ComPtr<IAsyncOperation<GattCommunicationStatus>> op;
    if (FAILED(c->WriteClientCharacteristicConfigurationDescriptorAsync(GattClientCharacteristicConfigurationDescriptorValue_Notify, &op)) || FAILED(wait_for(op.Get(), 5000))) return 0;
    GattCommunicationStatus s = GattCommunicationStatus_Unreachable; op->GetResults(&s); return s == GattCommunicationStatus_Success;
}
static int t_cmd(S2Link *l, const uint8_t *d, int n) { return write_to(((Conn *)l->os)->cmd.Get(), d, n); }
static int t_rumble(S2Link *l, const uint8_t *d, int n) { return write_to(((Conn *)l->os)->rumble.Get(), d, n); }
static HRESULT on_value(IGattCharacteristic *c, void (*to)(S2Link *, const uint8_t *, int), S2Link *l, EventRegistrationToken *t) {
    return c->add_ValueChanged(Callback<ITypedEventHandler<GattCharacteristic *, GattValueChangedEventArgs *>>([to, l](IGattCharacteristic *, IGattValueChangedEventArgs *a) -> HRESULT {
        ComPtr<IBuffer> b; uint8_t d[160]; if (!l->gone && SUCCEEDED(a->get_CharacteristicValue(&b))) { int n = bytes(b.Get(), d, sizeof d); if (n) to(l, d, n); } return S_OK; }).Get(), t);
}
static int t_input(S2Link *l) {
    Conn *k = (Conn *)l->os; ComPtr<IGattCharacteristic3> c3; ComPtr<IAsyncOperation<GattDescriptorsResult *>> op; ComPtr<IGattDescriptorsResult> r; ComPtr<IVectorView<GattDescriptor *>> v; UINT32 n = 0;
    if (SUCCEEDED(k->input.As(&c3)) && SUCCEEDED(c3->GetDescriptorsWithCacheModeAsync(BluetoothCacheMode_Uncached, &op)) && SUCCEEDED(wait_for(op.Get(), 5000)) && SUCCEEDED(op->GetResults(&r)) && r && SUCCEEDED(r->get_Descriptors(&v)) && v) v->get_Size(&n);
    for (UINT32 i = 0; i < n; i++) {             // how often it reports
        ComPtr<IGattDescriptor> d; GUID u; static const uint8_t rate[2] = {0x85, 0}; ComPtr<IAsyncOperation<GattCommunicationStatus>> w; ComPtr<IBuffer> b = buffer(rate, 2);
        if (SUCCEEDED(v->GetAt(i, &d)) && SUCCEEDED(d->get_Uuid(&u)) && u == U_RATE && b && SUCCEEDED(d->WriteValueAsync(b.Get(), &w))) wait_for(w.Get(), 2000);
    }
    on_value(k->input.Get(), [](S2Link *q, const uint8_t *d, int m) { s2_report(q, d, m); }, l, &k->tIn);
    return notify_on(k->input.Get());
}
static int find_characteristics(Conn *k, int pid) {
    ComPtr<IBluetoothLEDevice3> d3; ComPtr<IAsyncOperation<GattDeviceServicesResult *>> op; ComPtr<IGattDeviceServicesResult> r; UINT32 n = 0;
    if (FAILED(k->dev.As(&d3)) || FAILED(d3->GetGattServicesWithCacheModeAsync(BluetoothCacheMode_Uncached, &op)) || FAILED(wait_for(op.Get(), 20000)) || FAILED(op->GetResults(&r)) || !r || FAILED(r->get_Services(&k->services)) || !k->services) return 0;
    k->services->get_Size(&n);
    for (UINT32 i = 0; i < n; i++) {
        ComPtr<IGattDeviceService> s; ComPtr<IGattDeviceService3> s3; ComPtr<IAsyncOperation<GattCharacteristicsResult *>> q; ComPtr<IGattCharacteristicsResult> cr; ComPtr<IVectorView<GattCharacteristic *>> v; UINT32 m = 0;
        if (FAILED(k->services->GetAt(i, &s)) || FAILED(s.As(&s3)) || FAILED(s3->GetCharacteristicsWithCacheModeAsync(BluetoothCacheMode_Uncached, &q)) || FAILED(wait_for(q.Get(), 10000)) || FAILED(q->GetResults(&cr)) || !cr || FAILED(cr->get_Characteristics(&v)) || !v) continue;
        v->get_Size(&m);
        for (UINT32 j = 0; j < m; j++) {
            ComPtr<IGattCharacteristic> c; GUID u; if (FAILED(v->GetAt(j, &c)) || FAILED(c->get_Uuid(&u))) continue;
            if (u == U_INPUT) k->input = c; else if (u == U_CMD) k->cmd = c; else if (u == U_REPLY) k->reply = c;
            else if (u == (pid == S2_PID_PRO ? U_RUMBLE_PRO : pid == S2_PID_L ? U_RUMBLE_L : U_RUMBLE_R)) k->rumble = c;
        }
    }
    return k->input && k->cmd && k->reply;
}
static void ask_for_speed(Conn *k) {             // Windows 11: short pauses between the reports, or the sticks lag
#ifdef ____x_ABI_CWindows_CDevices_CBluetooth_CIBluetoothLEPreferredConnectionParametersStatics_INTERFACE_DEFINED__
    ComPtr<IBluetoothLEDevice6> d6; ComPtr<IBluetoothLEPreferredConnectionParametersStatics> st; ComPtr<IBluetoothLEPreferredConnectionParameters> p; ComPtr<IBluetoothLEPreferredConnectionParametersRequest> rq;
    if (SUCCEEDED(k->dev.As(&d6)) && SUCCEEDED(RoGetActivationFactory(HStringReference(RuntimeClass_Windows_Devices_Bluetooth_BluetoothLEPreferredConnectionParameters).Get(), IID_PPV_ARGS(&st)))
        && SUCCEEDED(st->get_ThroughputOptimized(&p)) && SUCCEEDED(d6->RequestPreferredConnectionParameters(p.Get(), &rq))) rq.As(&k->fast);      // (counts as long as the request lives)
#else
    (void)k;
#endif
}
static DWORD WINAPI pad_thread(LPVOID arg) {
    int i = (int)(intptr_t)arg; S2Link *l = &g_slot[i].link; Conn *k = &g_slot[i].conn; ComPtr<IBluetoothLEDeviceStatics> st; ComPtr<IAsyncOperation<BluetoothLEDevice *>> op;
    RoInitialize(RO_INIT_MULTITHREADED);
    l->os = k; l->write_cmd = t_cmd; l->write_rumble = t_rumble; l->start_input = t_input; memcpy(l->host, g_host, 6);
    if (SUCCEEDED(RoGetActivationFactory(HStringReference(RuntimeClass_Windows_Devices_Bluetooth_BluetoothLEDevice).Get(), IID_PPV_ARGS(&st))) && SUCCEEDED(st->FromBluetoothAddressAsync(l->addr, &op)) && SUCCEEDED(wait_for(op.Get(), 10000))) op->GetResults(&k->dev);
    if (k->dev) {
        k->dev->add_ConnectionStatusChanged(Callback<ITypedEventHandler<BluetoothLEDevice *, IInspectable *>>([l](IBluetoothLEDevice *d, IInspectable *) -> HRESULT {
            BluetoothConnectionStatus s; if (SUCCEEDED(d->get_ConnectionStatus(&s)) && s == BluetoothConnectionStatus_Disconnected) InterlockedExchange(&l->gone, 1); return S_OK; }).Get(), &k->tDev);
        ask_for_speed(k);
        if (find_characteristics(k, l->pid) && SUCCEEDED(on_value(k->reply.Get(), s2_reply, l, &k->tRep)) && notify_on(k->reply.Get())) s2_run(l);
        else s2_say("failed", "Windows could not open the connection");
        InterlockedExchange(&l->gone, 1);
        if (k->input && k->tIn.value) k->input->remove_ValueChanged(k->tIn);
        if (k->reply && k->tRep.value) k->reply->remove_ValueChanged(k->tRep);
        k->dev->remove_ConnectionStatusChanged(k->tDev);
        UINT32 n = 0; if (k->services) k->services->get_Size(&n);
        for (UINT32 j = 0; j < n; j++) { ComPtr<IGattDeviceService> s; ComPtr<IClosable> c; if (SUCCEEDED(k->services->GetAt(j, &s)) && SUCCEEDED(s.As(&c))) c->Close(); }
        ComPtr<IClosable> c; if (SUCCEEDED(k->dev.As(&c))) c->Close();
    } else s2_say("failed", "the controller did not answer");
    Sleep(200);                                  // (a last event may still be on its way to the handlers above)
    AcquireSRWLockExclusive(&g_seen_lock); for (auto &q : g_seen) if (q.addr == l->addr) q.until = GetTickCount64() + 3000; ReleaseSRWLockExclusive(&g_seen_lock);
    *k = Conn(); RoUninitialize(); InterlockedExchange(&g_slot[i].used, 0);
    return 0;
}
static HRESULT on_advert(IBluetoothLEAdvertisementReceivedEventArgs *a) {
    ComPtr<IBluetoothLEAdvertisement> ad; ComPtr<IVector<BluetoothLEManufacturerData *>> v; UINT32 n = 0; UINT64 addr = 0;
    if (FAILED(a->get_BluetoothAddress(&addr)) || FAILED(a->get_Advertisement(&ad)) || FAILED(ad->get_ManufacturerData(&v)) || FAILED(v->get_Size(&n))) return S_OK;
    for (UINT32 i = 0; i < n; i++) {
        ComPtr<IBluetoothLEManufacturerData> m; UINT16 co = 0; ComPtr<IBuffer> b; uint8_t d[64]; int pid = 0, use, at = -1;
        if (FAILED(v->GetAt(i, &m)) || FAILED(m->get_CompanyId(&co)) || co != S2_COMPANY || FAILED(m->get_Data(&b)) || !(use = s2_advert(d, bytes(b.Get(), d, sizeof d), g_host, &pid))) continue;
        AcquireSRWLockExclusive(&g_seen_lock);
        for (int k = 0; k < 16; k++) if (g_seen[k].addr == addr) at = k;
        for (int k = 0; k < 16 && at < 0; k++) if (!g_seen[k].addr) { at = k; g_seen[k].until = 0; }
        if (at >= 0) { g_seen[at].addr = addr; g_seen[at].pid = pid; g_seen[at].pairing = use == S2_PAIR ? 1 : 2; }      // (2: it knows this PC already)
        ReleaseSRWLockExclusive(&g_seen_lock);
    }
    return S_OK;
}
static DWORD WINAPI listen_thread(LPVOID) {
    ComPtr<IBluetoothAdapterStatics> as; ComPtr<IBluetoothAdapter> ad; ComPtr<IInspectable> o; ComPtr<IBluetoothLEAdvertisementWatcher> w; EventRegistrationToken t; UINT64 host = 0; boolean le = 0; int told = 0;
    RoInitialize(RO_INIT_MULTITHREADED);
    RoGetActivationFactory(HStringReference(RuntimeClass_Windows_Security_Cryptography_CryptographicBuffer).Get(), IID_PPV_ARGS(&g_buf));
    for (;; Sleep(3000)) {                       // Bluetooth can be switched on later
        ComPtr<IAsyncOperation<BluetoothAdapter *>> op; ad.Reset();
        if (!as && FAILED(RoGetActivationFactory(HStringReference(RuntimeClass_Windows_Devices_Bluetooth_BluetoothAdapter).Get(), IID_PPV_ARGS(&as)))) { s2_say("off", "this Windows has no Bluetooth LE"); return 0; }
        if (SUCCEEDED(as->GetDefaultAsync(&op)) && SUCCEEDED(wait_for(op.Get(), 5000))) op->GetResults(&ad);
        if (ad && SUCCEEDED(ad->get_BluetoothAddress(&host)) && host && SUCCEEDED(ad->get_IsLowEnergySupported(&le)) && le) {
            for (int i = 0; i < 6; i++) g_host[i] = (uint8_t)(host >> (8 * i));
            w.Reset(); o.Reset();
            if (SUCCEEDED(RoActivateInstance(HStringReference(RuntimeClass_Windows_Devices_Bluetooth_Advertisement_BluetoothLEAdvertisementWatcher).Get(), &o)) && SUCCEEDED(o.As(&w))) {
                w->put_ScanningMode(BluetoothLEScanningMode_Active);
                w->add_Received(Callback<ITypedEventHandler<BluetoothLEAdvertisementWatcher *, BluetoothLEAdvertisementReceivedEventArgs *>>([](IBluetoothLEAdvertisementWatcher *, IBluetoothLEAdvertisementReceivedEventArgs *a) -> HRESULT { return on_advert(a); }).Get(), &t);
                BluetoothLEAdvertisementWatcherStatus st = BluetoothLEAdvertisementWatcherStatus_Created;
                if (SUCCEEDED(w->Start())) { Sleep(300); w->get_Status(&st); }
                if (st == BluetoothLEAdvertisementWatcherStatus_Started) { s2_say("looking", ""); told = 0; for (;;) {
                    Sleep(50); w->get_Status(&st); if (st != BluetoothLEAdvertisementWatcherStatus_Started && st != BluetoothLEAdvertisementWatcherStatus_Created) break;      // Bluetooth was switched off
                    AcquireSRWLockExclusive(&g_seen_lock);
                    for (auto &q : g_seen) {
                        int s = -1, busy = 0; if (g_stop || !q.pairing || GetTickCount64() < q.until) continue;
                        for (int i = 0; i < S2_MAX; i++) { if (g_slot[i].used) busy |= g_slot[i].link.addr == q.addr; else if (s < 0) s = i; }
                        if (busy || s < 0) { q.pairing = 0; continue; }
                        InterlockedExchange(&g_slot[s].used, 1); memset(&g_slot[s].link, 0, sizeof g_slot[s].link); g_slot[s].link.addr = q.addr; g_slot[s].link.pid = q.pid; g_slot[s].link.pairing = q.pairing == 1; q.pairing = 0; q.until = GetTickCount64() + 3000;
                        HANDLE h = CreateThread(NULL, 0, pad_thread, (LPVOID)(intptr_t)s, 0, NULL); if (h) CloseHandle(h); else InterlockedExchange(&g_slot[s].used, 0);
                    }
                    ReleaseSRWLockExclusive(&g_seen_lock);
                } }
            }
        }
        if (!told++) s2_say("nobluetooth", "Bluetooth is off, or this PC has none");
    }
}
extern "C" void s2_stop(void) {                  // a hang-up the controller understands: it can be found again at once
    int busy = 0; InterlockedExchange(&g_stop, 1);
    for (auto &s : g_slot) if (s.used) { InterlockedExchange(&s.link.gone, 1); busy = 1; }
    for (int i = 0; busy && i < 150; i++) { busy = 0; for (auto &s : g_slot) busy |= s.used != 0; Sleep(10); }
}
extern "C" int s2_transport_start(void) { HANDLE h = CreateThread(NULL, 0, listen_thread, NULL, 0, NULL); if (h) CloseHandle(h); return h != NULL; }
#endif
