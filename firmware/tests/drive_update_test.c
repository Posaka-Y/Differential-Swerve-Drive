#include "protocol/drive_update.h"
#undef NDEBUG
#include <assert.h>
#include <string.h>

static drive_update_t s;
static const uint8_t uid[12] = "BOARD1234567";
static uint8_t request[32], reply[32], image[UPDATE_CAPACITY];
static unsigned installs;
static bool fail;

static bool install(const uint8_t *src, uint32_t size, uint32_t crc)
{
    ++installs;
    assert(size == s.size && crc == s.crc && !memcmp(src, image, size));
    return !fail;
}

static void put(uint8_t *p, uint32_t x) { memcpy(p, &x, 4); }
static uint32_t get(const uint8_t *p) { uint32_t x; memcpy(&x, p, 4); return x; }

static void frame(const char *op, uint32_t session, uint32_t arg)
{
    memcpy(request, op, 4);
    put(request+4, session);
    put(request+8, arg);
    memcpy(request+12, uid, 12);
    put(request+24, 0);
    memcpy(request+28, "UPD1", 4);
}

static update_action_t send(void)
{
    return update_request(&s, request, uid, true, install, reply);
}

static uint32_t expect(unsigned status)
{
    assert(send() == UPDATE_REPLY);
    assert(!memcmp(reply, "UPA1", 4) && !memcmp(reply+4, request+4, 4));
    assert(!memcmp(reply+8, request, 4) && !memcmp(reply+20, uid, 12));
    assert(get(reply+12) == status);
    return get(reply+16);
}

static void transfer(unsigned token, unsigned size, uint32_t crc)
{
    frame("BEGN", token, size);
    put(request+24, crc);
    assert(expect(0) == 0);
    frame("DONE", token, size);
    expect(3);
    frame("DATA", token, 16);
    expect(5);
    for (unsigned i = 0; i < size; i += 16) {
        frame("DATA", token, i);
        uint32_t n = size-i < 16 ? size-i : 16;
        memset(request+12, 0xff, 16);
        memcpy(request+12, image+i, n);
        if (n != 16) {
            request[27] = 0;
            expect(5);
            request[27] = 0xff;
        }
        assert(expect(0) == i+n);
        assert(expect(0) == i+n);
        request[12] ^= 1;
        expect(5);
    }
    frame("BEGN", token, size);
    put(request+24, crc);
    assert(expect(0) == size);
    frame("DONE", token, size);
}

int main(void)
{
    assert(update_crc((const uint8_t *)"123456789", 9) == 0xcbf43926U);
    frame("BOOT", 1, 0);
    assert(update_boot_request(request, uid));
    request[12] ^= 1;
    assert(!update_boot_request(request, uid));
    frame("INFO", 0, 0);
    assert(send() == UPDATE_IGNORE);
    frame("INFO", 1, 0);
    assert(expect(0) == 1 && !s.session);
    request[31] = 0;
    assert(send() == UPDATE_IGNORE);
    frame("BEGN", 1, UPDATE_CAPACITY+1);
    expect(3);
    frame("BEGN", 1, 537);
    assert(update_request(&s, request, uid, false, install, reply) == UPDATE_REPLY);
    assert(get(reply+12) == 1 && !s.session);
    request[12] ^= 1;
    expect(2);
    frame("DATA", 2, 0);
    expect(4);
    put(image, 0x20018000);
    put(image+4, UPDATE_BASE+UPDATE_CODE+1);
    transfer(3, 537, update_crc(image, 537));
    expect(7); /* wrong board */
    memcpy(image+0x200, UPDATE_MARKER, 16);
    transfer(4, 537, update_crc(image, 537)^1);
    expect(6);
    put(image+4, UPDATE_BASE+537);
    transfer(5, 537, update_crc(image, 537));
    expect(7);
    assert(installs == 0);
    put(image+4, UPDATE_BASE+UPDATE_CODE+1);
    transfer(6, 537, update_crc(image, 537));
    fail = true;
    expect(8);
    assert(!s.done && installs == 1);
    fail = false;
    assert(expect(0) == s.crc);
    assert(expect(0) == s.crc && installs == 2);
    frame("RUN!", 6, 537);
    request[12] ^= 1;
    assert(send() == UPDATE_IGNORE);
    request[12] ^= 1;
    assert(send() == UPDATE_RUN);
    transfer(7, UPDATE_CAPACITY, update_crc(image, UPDATE_CAPACITY));
    assert(expect(0) == s.crc && installs == 3);
    return 0;
}
