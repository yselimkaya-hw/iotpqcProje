# make            -> build/<uygulama>/{olcum,imza,dogrula}.elf
# Derleme ayarları pqm4'ün varsayılanlarıyla aynıdır (-O3, sert FPU).
PQM4 := deps/pqm4
SCHEMES := falcon-padded-512_m4f ml-dsa-44_m4f ml-dsa-44_m4fstack ml-dsa-65_m4fstack
ROLES := olcum imza dogrula

DIR_falcon-padded-512_m4f := crypto_sign/fndsa_provisional-512/m4f
DIR_ml-dsa-44_m4f := crypto_sign/ml-dsa-44/m4f
DIR_ml-dsa-44_m4fstack := crypto_sign/ml-dsa-44/m4fstack
DIR_ml-dsa-65_m4fstack := crypto_sign/ml-dsa-65/m4fstack

DEFINE_olcum :=
DEFINE_imza := -DROLE_SIGN
DEFINE_dogrula := -DROLE_VERIFY

CC := arm-none-eabi-gcc
CFLAGS := -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16 -O3 -std=gnu99 \
	-ffreestanding -ffunction-sections -fdata-sections -fno-common -w \
	-Ilibc -I$(PQM4)/common -I$(PQM4)/mupq/common -DPQM4 -DMUPQ
LDFLAGS := -nostdlib -nostartfiles -T link.ld -Wl,--gc-sections
COMMON := $(PQM4)/mupq/common/fips202.c $(PQM4)/common/keccakf1600.S

all: $(foreach s,$(SCHEMES),$(foreach r,$(ROLES),build/$(s)/$(r).elf))

build/libc.o: libc/libc.c libc/string.h
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -fno-tree-loop-distribute-patterns -c $< -o $@

# Her uygulama kendi klasöründe: dosya adları (sign.c, poly.c...) algoritmalar arasında çakışır.
define SCHEME
SRC_$(1) := $$(filter-out %/sysrng.c,$$(wildcard $(PQM4)/$(DIR_$(1))/*.c $(PQM4)/$(DIR_$(1))/*.s $(PQM4)/$(DIR_$(1))/*.S))
OBJ_$(1) := $$(patsubst %,build/$(1)/obj/%.o,$$(notdir $$(SRC_$(1))) $$(notdir $(COMMON)))
build/$(1)/obj/%.o: $(PQM4)/$(DIR_$(1))/%
	@mkdir -p $$(@D)
	$(CC) $(CFLAGS) -I$(PQM4)/$(DIR_$(1)) -c $$< -o $$@
build/$(1)/obj/fips202.c.o: $(PQM4)/mupq/common/fips202.c
	@mkdir -p $$(@D)
	$(CC) $(CFLAGS) -c $$< -o $$@
build/$(1)/obj/keccakf1600.S.o: $(PQM4)/common/keccakf1600.S
	@mkdir -p $$(@D)
	$(CC) $(CFLAGS) -c $$< -o $$@
build/$(1)/%.elf: main.c start.c start.h link.ld build/libc.o $$(OBJ_$(1))
	$(CC) $(CFLAGS) $$(DEFINE_$$*) -I$(PQM4)/$(DIR_$(1)) main.c start.c $$(OBJ_$(1)) build/libc.o \
		-lgcc $(LDFLAGS) -Wl,-Map=build/$(1)/$$*.map -o $$@
endef
$(foreach s,$(SCHEMES),$(eval $(call SCHEME,$(s))))

# Analitik seçicinin komut sayısı (scripts/onboard_model.py). model_data.h ve onboard_cases.h o
# script tarafından yazılır. -fstack-usage: fonksiyon başına stack (build/onboard/*.su).
SELECTOR := ../selector
build/onboard/model.o: $(SELECTOR)/model.c $(SELECTOR)/model.h $(SELECTOR)/model_data.h
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) -fstack-usage -I$(SELECTOR) -c $< -o $@
build/onboard/onboard.elf: onboard.c onboard_cases.h start.c start.h link.ld build/libc.o build/onboard/model.o
	$(CC) $(CFLAGS) -I$(SELECTOR) onboard.c start.c build/onboard/model.o build/libc.o -lgcc \
		$(LDFLAGS) -Wl,-Map=build/onboard/onboard.map -o $@
onboard: build/onboard/onboard.elf

clean:
	rm -rf build

.PHONY: all clean onboard
.SECONDARY:
