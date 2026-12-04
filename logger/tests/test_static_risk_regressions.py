"""Native regressions for memory boundaries and failure paths; no device access."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class StaticRiskRegressions(unittest.TestCase):
    def compile_and_run(self, source, files=(), includes=(), defines=(), libraries=()):
        with tempfile.TemporaryDirectory(prefix="lc400-static-safety-") as folder:
            directory = Path(folder)
            harness = directory / "regression.c"
            harness.write_text(source)
            executable = directory / "regression"
            command = ["cc", "-std=gnu99", "-O1", "-g", "-fsanitize=address,undefined",
                       "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
                       "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections"]
            command += ["-I" + str(ROOT / path) for path in includes]
            command += ["-D" + value for value in defines]
            command += [str(harness)] + [str(ROOT / path) for path in files]
            command += list(libraries) + ["-o", str(executable)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            environment = dict(os.environ, ASAN_OPTIONS="detect_leaks=1",
                               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
            result = subprocess.run([str(executable)], env=environment,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_register_access_preserves_layout_and_valid_values(self):
        self.compile_and_run(r'''
#include <assert.h>
#include "address_map.h"
volatile RegistersModel RegM;
volatile RankModel RankM;
int main(void) {
    assert(sizeof(RegistersModel) == 2 * (65535 + 65535));
    RegM.Hold[0] = 0xA55A;
    RegM.Hold[34464] = 0x55AA;
    for (int address = 0; address < INPUT_SIZE; address++) {
        unsigned short value = (unsigned short)(address ^ 0x1234);
        SET_INPUT(address, value);
        assert(GET_INPUT(address) == value);
        assert(RegM.Input[address] == value);
    }
    int invalid[] = {-1, INPUT_SIZE, 99999, 100000};
    for (unsigned i = 0; i < sizeof(invalid) / sizeof(invalid[0]); i++) {
        assert(GET_INPUT(invalid[i]) == 0);
        SET_INPUT(invalid[i], 0xFFFF);
    }
    assert(RegM.Hold[0] == 0xA55A);
    assert(RegM.Hold[34464] == 0x55AA);
    return 0;
}
''', includes=("logger/base",))

    def test_period_parser_accepts_existing_schedule_values(self):
        self.compile_and_run(r'''
#include <assert.h>
#include "app_config.h"
int main(void) {
    period value = {0};
    assert(fill_period("00:00:23:59:-100:200", &value) == 0);
    assert(value.bh == 0 && value.bm == 0 && value.eh == 23 && value.em == 59);
    assert(value.active_power == -100 && value.reactive_power == 200);
    value.bh = 10;
    assert(fill_period("invalid", &value) == -1);
    assert(value.bh == 10);
    return 0;
}
''', files=("logger/lib/app_config.c",), includes=self.logger_includes())

    def test_register_time_parser_writes_only_sixteen_bit_fields(self):
        source = (ROOT / "logger/logic/state_sub.c").read_text()
        blocks = source.split("int ret = sscanf(time_str,")[1:]
        self.assertEqual(len(blocks), 2)
        for index, block in enumerate(blocks):
            parsing = "int ret = sscanf(time_str," + block[:block.index(";") + 1]
            harness = r'''
#include <assert.h>
#include <stdio.h>
#include "main.h"
int main(void) {
    const char *time_str = "2026-12-03 23:59:58";
    INT16U year = 0, month = 0, day = 0, hour = 0, minute = 0, second = 0;
''' + parsing + r'''
    assert(ret == 6);
    assert(year == 2026 && month == 12 && day == 3);
    assert(hour == 23 && minute == 59 && second == 58);
    return 0;
}
'''
            with self.subTest(parser=index):
                self.compile_and_run(harness, includes=self.logger_includes())

    def test_state_mapping_keeps_known_states_and_defines_fallback(self):
        for filename in ("state_sys.c", "state_sys_trina.c", "blackstart_sys.c"):
            source = (ROOT / "logger/logic" / filename).read_text()
            start = source.index("static INT16U calc_sys_status_out(")
            opening = source.index("{", start)
            depth, end = 1, opening + 1
            while depth:
                depth += (source[end] == "{") - (source[end] == "}")
                end += 1
            function = source[start:end]
            harness = r'''
#include <assert.h>
#include "main.h"
volatile RegistersModel RegM;
static sysPara configuration;
sysPara *SysConf_GetInfo(void) { return &configuration; }
''' + function + r'''
int main(void) {
    assert(calc_sys_status_out(0, SYSWarn) == WARN);
    assert(calc_sys_status_out(0, SYSFault) == FAULT);
    assert(calc_sys_status_out(0, SYSRun) == SYSRun);
    SET_INPUT(STATUS_WORD1, 0xF);
    assert(calc_sys_status_out(0, SYSInit) == SYSInit);
    SET_INPUT(STATUS_WORD1, 0);
    assert(calc_sys_status_out(0, SYSInit) == ALARM);
    assert(calc_sys_status_out(0, 65534) == 65534);
    return 0;
}
'''
            with self.subTest(source=filename):
                self.compile_and_run(harness, includes=self.logger_includes())

    @staticmethod
    def logger_includes():
        return tuple("logger/" + name for name in
                     ("base", "lib", "bms", "pcs", "dido", "logic", "cJSON",
                      "cem9000", "dsp", "sort", "whitelist", "tcp_server",
                      "web_server", "p2p_server", "serival_device", "mysqlib/include"))

    def test_pcs_address_mapping_preserves_all_valid_ranges(self):
        source = (ROOT / "logger/tcp_server/modbus_tcp_server.c").read_text()
        start = source.index("INT16U PCSnum_calculate(")
        opening = source.index("{", start)
        depth, end = 1, opening + 1
        while depth:
            depth += (source[end] == "{") - (source[end] == "}")
            end += 1
        self.compile_and_run('#include <assert.h>\n#include "main.h"\n' + source[start:end] + r'''
int main(void) {
    for (unsigned address = 0; address <= 65535; address++) {
        unsigned expected = 65535;
        if ((address >= 12000 && address <= 12033) ||
            (address >= 27000 && address <= 27220)) expected = 0;
        else if (address >= 12300 && address <= 12333) expected = 1;
        else if ((address >= 12600 && address <= 12633) ||
                 (address >= 27300 && address <= 27520)) expected = 2;
        else if (address >= 12900 && address <= 12933) expected = 3;
        assert(PCSnum_calculate(address) == expected);
    }
    return 0;
}
''', includes=self.logger_includes())

    def test_json_roundtrip_and_invalid_inputs(self):
        self.compile_and_run(r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"
int main(void) {
    const char *valid[] = {"\"\"", "[1,true,null]", "{\"x\":\"a\\nb\",\"y\":[]}"};
    for (unsigned i = 0; i < sizeof(valid) / sizeof(valid[0]); i++) {
        cJSON *first = cJSON_Parse(valid[i]);
        assert(first);
        char *encoded = cJSON_PrintUnformatted(first);
        assert(encoded);
        cJSON *second = cJSON_Parse(encoded);
        assert(second && cJSON_Compare(first, second, 1));
        free(encoded);
        cJSON_Delete(second);
        cJSON_Delete(first);
    }
    assert(cJSON_Parse(NULL) == NULL);
    assert(cJSON_Parse("") == NULL);
    assert(cJSON_Parse("[1,") == NULL);
    assert(cJSON_Parse("{\"x\":") == NULL);
    assert(cJSON_Parse("\"unterminated") == NULL);
    return 0;
}
''', files=("logger/cJSON/cJSON.c",), includes=("logger/cJSON",), libraries=("-lm",))

    def test_rpmsg_closes_descriptors_on_every_write_failure(self):
        self.compile_and_run(r'''
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <sys/types.h>
int bind_rpmsg_chrdev(const char *name);
int unbind_rpmsg_chrdev(const char *name);
static int opened, closed, writes, fail_write;
int __wrap_open(const char *name, int flags, ...) {
    (void)name; (void)flags;
    opened++;
    return opened + 100;
}
int __wrap_open64(const char *name, int flags, ...) {
    return __wrap_open(name, flags);
}
ssize_t __wrap_write(int fd, const void *buffer, size_t size) {
    (void)fd; (void)buffer;
    if (++writes == fail_write) { errno = EIO; return -1; }
    return (ssize_t)size;
}
int __wrap_close(int fd) { (void)fd; closed++; errno = EBADF; return 0; }
int main(void) {
    for (int fail = 0; fail <= 2; fail++) {
        opened = closed = writes = 0; fail_write = fail;
        int result = bind_rpmsg_chrdev("dummy");
        assert(result == (fail ? -EINVAL : 0));
        assert(opened == closed);
        if (fail) assert(errno == EIO);
    }
    opened = closed = writes = 0; fail_write = 1;
    assert(unbind_rpmsg_chrdev("dummy") == -EINVAL);
    assert(opened == 1 && closed == 1 && errno == EIO);
    return 0;
}
''', files=("goose/goose_test/rpch_common.c",), includes=("goose/goose_test",),
                             libraries=("-Wl,--wrap=open", "-Wl,--wrap=open64",
                                        "-Wl,--wrap=write", "-Wl,--wrap=close"))

    def iec_includes(self):
        base = "goose/libiec61850/"
        return tuple(base + name for name in
                     ("src", "src/iec61850/inc", "src/iec61850/inc_private",
                      "src/common/inc", "src/goose", "src/mms/inc",
                      "src/mms/inc_private", "src/mms/iso_mms",
                      "src/mms/iso_mms/asn1c", "src/logging", "hal/inc", "config"))

    def test_mms_sizing_with_null_buffer_is_not_a_null_dereference(self):
        library = os.environ.get("GOOSE_TEST_LIBIEC")
        if not library:
            self.skipTest("GOOSE_TEST_LIBIEC must name a native libiec61850.so")
        source = ROOT / "goose/libiec61850/src/mms/iso_mms/server/mms_association_service.c"
        self.compile_and_run('#include <assert.h>\n#include "' + str(source) + '"\n' + r'''
int main(void) {
    assert(encodeInitResponseDetail(NULL, NULL, 0, false) == 24);
    assert(encodeInitResponseDetail(NULL, NULL, 0, true) == -1);
    return 0;
}
''', includes=self.iec_includes(),
                             libraries=(library, "-Wl,-rpath," + str(Path(library).parent)))
        source = ROOT / "goose/libiec61850/src/mms/iso_presentation/iso_presentation.c"
        self.compile_and_run('#include <assert.h>\n#include "' + str(source) + '"\n' + r'''
int main(void) {
    const int lengths[] = {0, 1, 127, 128, 255, 256, 4096};
    for (unsigned i = 0; i < sizeof(lengths) / sizeof(lengths[0]); i++) {
        struct sBufferChain payload = {0};
        payload.length = lengths[i];
        uint8_t buffer[64] = {0};
        int size = encodeUserData(NULL, 0, &payload, false, 1);
        int written = encodeUserData(buffer, 0, &payload, true, 1);
        assert(size == written + payload.length);
        assert(buffer[0] == 0x61);
    }
    return 0;
}
''', files=("goose/libiec61850/src/mms/asn1/ber_encoder.c",),
                             includes=self.iec_includes(),
                             libraries=(library, "-Wl,-rpath," + str(Path(library).parent)))

    def test_sqlite_storage_cleans_up_allocation_failures(self):
        sdk = os.environ.get("SQLITE_TEST_INCLUDE")
        if not sdk:
            self.skipTest("SQLITE_TEST_INCLUDE must contain sqlite3.h")
        self.compile_and_run(r'''
#include <assert.h>
#include <stdlib.h>
#include "logging_api.h"
static unsigned allocation, fail_at;
void *__real_malloc(size_t size);
void *__real_calloc(size_t count, size_t size);
void *__wrap_malloc(size_t size) {
    if (++allocation == fail_at) return NULL;
    return __real_malloc(size);
}
void *__wrap_calloc(size_t count, size_t size) {
    if (++allocation == fail_at) return NULL;
    return __real_calloc(count, size);
}
int main(void) {
    for (unsigned fail = 1; fail <= 3; fail++) {
        allocation = 0; fail_at = fail;
        assert(SqliteLogStorage_createInstance(":memory:") == NULL);
    }
    allocation = fail_at = 0;
    LogStorage storage = SqliteLogStorage_createInstance(":memory:");
    assert(storage);
    assert(storage->addEntry(storage, 123456789) != 0);
    storage->destroy(storage);
    assert(SqliteLogStorage_createInstance(NULL) == NULL);
    return 0;
}
''', files=("goose/libiec61850/src/logging/drivers/sqlite/log_storage_sqlite.c",),
                             includes=self.iec_includes() + (sdk,),
                             libraries=("-Wl,--wrap=malloc", "-Wl,--wrap=calloc",
                                        "-l:libsqlite3.so.0"))


if __name__ == "__main__":
    unittest.main()
