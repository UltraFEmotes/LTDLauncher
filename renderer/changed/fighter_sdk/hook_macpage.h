/* New code in a signed code page (macOS): an Apple chip does not let us write there, so the page is copied, the copy gets the new code and
 * is mapped over it in one step. Threads that run code of that page see the old or the new one. */
#include <libkern/OSCacheControl.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <sys/mman.h>
#include <unistd.h>

static int hk_patch(uint8_t *at, const void *code, size_t n) {
    const size_t page = (size_t)getpagesize();
    uint8_t *old = (uint8_t *)((uintptr_t)at & ~(uintptr_t)(page - 1));
    const size_t size = (size_t)(at + n - old + page - 1) & ~(page - 1);       /* two pages when the code lies across their border */
#ifdef __x86_64__                              /* Intel may write there. Rosetta 2 needs it that way: it goes on running the old code of a page that was swapped */
    if (!mprotect(old, size, PROT_READ | PROT_WRITE | PROT_EXEC)) {
        memcpy(at, code, n);
        mprotect(old, size, PROT_READ | PROT_EXEC);
        return 1;
    }
#endif
    mach_vm_address_t copy = 0, to = (mach_vm_address_t)(uintptr_t)old;
    vm_prot_t cur, max;
    if (mach_vm_allocate(mach_task_self(), &copy, size, VM_FLAGS_ANYWHERE) != KERN_SUCCESS) return 0;
    memcpy((void *)(uintptr_t)copy, old, size);
    memcpy((uint8_t *)(uintptr_t)copy + (at - old), code, n);
    sys_icache_invalidate((void *)(uintptr_t)copy, size);
    int ok = !mprotect((void *)(uintptr_t)copy, size, PROT_READ | PROT_EXEC)
             && mach_vm_remap(mach_task_self(), &to, size, 0, VM_FLAGS_FIXED | VM_FLAGS_OVERWRITE, mach_task_self(), copy, FALSE, &cur, &max, VM_INHERIT_COPY) == KERN_SUCCESS;
    mach_vm_deallocate(mach_task_self(), copy, size);
    if (ok) sys_icache_invalidate(at, n);
    return ok;
}
