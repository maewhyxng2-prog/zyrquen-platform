#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>
#include <unistd.h>
#include <vulkan/vulkan.h>
#define CHECK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "VK_ERROR %d at line %d\n", r_, __LINE__); return 1; } } while (0)
enum { S_X = 0, S_H = 768, S_Q = 1536, S_K = 2304, S_V = 3072,
       S_ATTN = 3840, S_GATE = 4608, S_UP = 6656, S_ACT = 8704,
       S_DOWN = 10752, S_X1 = 11520, S_XINIT = 12288, ACT_FLOATS = 13056 };
static VkDevice dev; static VkQueue queue;
static VkPipeline matvec_pipe, elem_pipe;
static VkPipelineLayout matvec_layout, elem_layout;
static VkDescriptorSet matvec_sets[7], elem_set;
static uint32_t weight_offset_divisor = 4;
static uint32_t rows_per_wg = 1;
static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}
static int find_mem(VkPhysicalDevice pd, uint32_t bits, uint32_t *out) {
    VkPhysicalDeviceMemoryProperties mp; vkGetPhysicalDeviceMemoryProperties(pd, &mp);
    VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                 VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) {
            *out = i; return 0;
        }
    return 1;
}
static int make_buffer(VkPhysicalDevice pd, VkDeviceSize size, VkBuffer *buf,
                       VkDeviceMemory *mem, void **mapped) {
    VkBufferCreateInfo bi = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bi.size = size; bi.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    bi.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    CHECK(vkCreateBuffer(dev, &bi, NULL, buf));
    VkMemoryRequirements req; vkGetBufferMemoryRequirements(dev, *buf, &req);
    uint32_t type;
    if (find_mem(pd, req.memoryTypeBits, &type)) return 1;
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = req.size; ai.memoryTypeIndex = type;
    CHECK(vkAllocateMemory(dev, &ai, NULL, mem));
    CHECK(vkBindBufferMemory(dev, *buf, *mem, 0));
    CHECK(vkMapMemory(dev, *mem, 0, size, 0, mapped));
    return 0;
}
static int read_floats(const char *dir, const char *name, float *dst, size_t n) {
    char path[1024]; snprintf(path, sizeof(path), "%s/%s.bin", dir, name);
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); return 1; }
    size_t got = fread(dst, 4, n, f); fclose(f);
    if (got != n) { fprintf(stderr, "SHORT_READ %s %zu/%zu\n", path, got, n); return 1; }
    return 0;
}
static int make_layout(int nbind, uint32_t push_bytes,
                       VkDescriptorSetLayout *dlayout, VkPipelineLayout *layout) {
    VkDescriptorSetLayoutBinding binds[3];
    for (int i = 0; i < nbind; i++) {
        binds[i] = (VkDescriptorSetLayoutBinding){0};
        binds[i].binding = i; binds[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        binds[i].descriptorCount = 1; binds[i].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
    }
    VkDescriptorSetLayoutCreateInfo dlci = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    dlci.bindingCount = nbind; dlci.pBindings = binds;
    CHECK(vkCreateDescriptorSetLayout(dev, &dlci, NULL, dlayout));
    VkPushConstantRange pcr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, push_bytes};
    VkPipelineLayoutCreateInfo plci = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.setLayoutCount = 1; plci.pSetLayouts = dlayout;
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &pcr;
    CHECK(vkCreatePipelineLayout(dev, &plci, NULL, layout));
    return 0;
}
static int make_pipeline(const char *path, VkPipelineLayout layout, VkPipeline *pipe) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); return 1; }
    fseek(f, 0, SEEK_END); long size = ftell(f); fseek(f, 0, SEEK_SET);
    void *spv = malloc(size);
    if (fread(spv, 1, size, f) != (size_t)size) return 1;
    fclose(f);
    VkShaderModuleCreateInfo smci = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    smci.codeSize = size; smci.pCode = spv;
    VkShaderModule shader; CHECK(vkCreateShaderModule(dev, &smci, NULL, &shader));
    VkComputePipelineCreateInfo cpci = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    cpci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    cpci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    cpci.stage.module = shader; cpci.stage.pName = "main";
    cpci.layout = layout;
    CHECK(vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, pipe));
    return 0;
}
static void barrier(VkCommandBuffer cmd) {
    VkMemoryBarrier bar = {VK_STRUCTURE_TYPE_MEMORY_BARRIER};
    bar.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    bar.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
        VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &bar, 0, NULL, 0, NULL);
}
static void dispatch_matvec(VkCommandBuffer cmd, int set_idx,
                            uint32_t rows, uint32_t cols, uint32_t woffset) {
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, matvec_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE,
                            matvec_layout, 0, 1, &matvec_sets[set_idx], 0, NULL);
    uint32_t pc[3] = {rows, cols, woffset / weight_offset_divisor};
    vkCmdPushConstants(cmd, matvec_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), pc);
    vkCmdDispatch(cmd, (rows + rows_per_wg - 1) / rows_per_wg, 1, 1);
}
static void dispatch_elem(VkCommandBuffer cmd, uint32_t mode, uint32_t n,
                          uint32_t a, uint32_t b, uint32_t out, uint32_t normoff) {
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, elem_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE,
                            elem_layout, 0, 1, &elem_set, 0, NULL);
    uint32_t pc[6] = {mode, n, a, b, out, normoff};
    vkCmdPushConstants(cmd, elem_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), pc);
    vkCmdDispatch(cmd, mode == 0 ? 1 : (n + 255) / 256, 1, 1);
}
static double compare_slot(const char *dir, const float *act, uint32_t slot,
                           uint32_t n, const char *ref_name) {
    float *ref = malloc(n * 4);
    if (read_floats(dir, ref_name, ref, n)) return 1e9;
    double max_err = 0, sum_err = 0;
    for (uint32_t i = 0; i < n; i++) {
        double e = fabs((double)act[slot + i] - ref[i]);
        if (e > max_err) max_err = e;
        sum_err += e;
    }
    printf("FULL_LAYER0 %s max_abs_err=%.8f mean_abs_err=%.8f\n",
           ref_name, max_err, sum_err / n);
    free(ref);
    return max_err;
}
int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: %s matvec.spv elem.spv ref_dir [reps]\n", argv[0]);
        return 2;
    }
    const char *dir = argv[3];
    int reps = argc > 4 ? atoi(argv[4]) : 200;
    const char *mode = argc > 5 ? argv[5] : "full";
    int is_full = strncmp(mode, "full", 4) == 0;
    int is_empty = strcmp(mode, "empty") == 0;
    int is_elem = strcmp(mode, "elem_only") == 0;
    int is_matvec = strncmp(mode, "matvec", 6) == 0 && strstr(mode, "nobarrier") == NULL;
    int is_matvec_nb = strcmp(mode, "matvec_nobarrier") == 0;
    int use_fp16 = strstr(mode, "fp16") != NULL;
    int is_fused = strstr(mode, "fused") != NULL;
    weight_offset_divisor = use_fp16 ? 2 : 4;
    rows_per_wg = argc > 6 ? (uint32_t)atoi(argv[6]) : 1;
    if (rows_per_wg < 1 || rows_per_wg > 16) return 2;
    if (!is_full && !is_empty && !is_elem && !is_matvec && !is_matvec_nb) {
        fprintf(stderr, "UNKNOWN_MODE %s\n", mode);
        return 2;
    }
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "zyrquen-layer0-full"; app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    VkInstance inst; CHECK(vkCreateInstance(&ici, NULL, &inst));
    uint32_t ndev = 0; CHECK(vkEnumeratePhysicalDevices(inst, &ndev, NULL));
    VkPhysicalDevice *pds = malloc(ndev * sizeof(*pds));
    CHECK(vkEnumeratePhysicalDevices(inst, &ndev, pds));
    VkPhysicalDevice pd = pds[0]; VkPhysicalDeviceProperties props;
    for (uint32_t i = 0; i < ndev; i++) {
        vkGetPhysicalDeviceProperties(pds[i], &props);
        if (props.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU) { pd = pds[i]; break; }
    }
    vkGetPhysicalDeviceProperties(pd, &props);
    printf("DEVICE %s type=%d\n", props.deviceName, props.deviceType);
    uint32_t nqf = 0; vkGetPhysicalDeviceQueueFamilyProperties(pd, &nqf, NULL);
    VkQueueFamilyProperties *qfs = malloc(nqf * sizeof(*qfs));
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &nqf, qfs);
    uint32_t qfam = UINT32_MAX;
    for (uint32_t i = 0; i < nqf; i++)
        if (qfs[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { qfam = i; break; }
    if (qfam == UINT32_MAX) return 1;
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = qfam; qci.queueCount = 1; qci.pQueuePriorities = &prio;
    VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci;
    CHECK(vkCreateDevice(pd, &dci, NULL, &dev));
    vkGetDeviceQueue(dev, qfam, 0, &queue);
    const size_t weight_floats = 7077888;
    VkBuffer bw, bact, bnorm; VkDeviceMemory mw, mact, mnorm;
    void *pw, *pact, *pnorm;
    if (make_buffer(pd, weight_floats * 4, &bw, &mw, &pw)) return 1;
    if (make_buffer(pd, ACT_FLOATS * 4, &bact, &mact, &pact)) return 1;
    if (make_buffer(pd, 1536 * 4, &bnorm, &mnorm, &pnorm)) return 1;
    float *act = pact, *normw = pnorm;
    memset(act, 0, ACT_FLOATS * 4);
    if (use_fp16) {
        if (read_floats(dir, "weights_fp16", pw, weight_floats / 2)) return 1;
    } else if (read_floats(dir, "weights", pw, weight_floats)) return 1;
    if (read_floats(dir, "x", act + S_X, 768)) return 1;
    if (read_floats(dir, "x", act + S_XINIT, 768)) return 1;
    if (read_floats(dir, "norm1_w", normw, 768)) return 1;
    if (read_floats(dir, "norm2_w", normw + 768, 768)) return 1;
    if (read_floats(dir, "h1", act + S_H, 768)) return 1;
    if (read_floats(dir, "v", act + S_V, 768)) return 1;
    if (read_floats(dir, "attn", act + S_ATTN, 768)) return 1;
    if (read_floats(dir, "gate", act + S_GATE, 2048)) return 1;
    if (read_floats(dir, "up", act + S_UP, 2048)) return 1;
    if (read_floats(dir, "act", act + S_ACT, 2048)) return 1;
    if (read_floats(dir, "down", act + S_DOWN, 768)) return 1;
    VkDescriptorSetLayout matvec_dlayout, elem_dlayout;
    if (make_layout(3, 12, &matvec_dlayout, &matvec_layout)) return 1;
    if (make_layout(2, 24, &elem_dlayout, &elem_layout)) return 1;
    if (make_pipeline(argv[1], matvec_layout, &matvec_pipe)) return 1;
    if (make_pipeline(argv[2], elem_layout, &elem_pipe)) return 1;
    VkDescriptorPoolSize dps = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 23};
    VkDescriptorPoolCreateInfo dpci = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    dpci.maxSets = 8; dpci.poolSizeCount = 1; dpci.pPoolSizes = &dps;
    VkDescriptorPool dpool; CHECK(vkCreateDescriptorPool(dev, &dpci, NULL, &dpool));
    static const uint32_t vec_slots[7] = {S_H, S_H, S_H, S_V, S_H, S_H, S_ACT};
    static const uint32_t out_slots[7] = {S_Q, S_K, S_V, S_ATTN, S_GATE, S_UP, S_DOWN};
    for (int s = 0; s < 7; s++) {
        VkDescriptorSetAllocateInfo dsai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
        dsai.descriptorPool = dpool; dsai.descriptorSetCount = 1;
        dsai.pSetLayouts = &matvec_dlayout;
        CHECK(vkAllocateDescriptorSets(dev, &dsai, &matvec_sets[s]));
        VkDescriptorBufferInfo dbi[3] = {
            {bw, 0, weight_floats * 4},
            {bact, vec_slots[s] * 4, (ACT_FLOATS - vec_slots[s]) * 4},
            {bact, out_slots[s] * 4, (ACT_FLOATS - out_slots[s]) * 4},
        };
        VkWriteDescriptorSet writes[3];
        for (int i = 0; i < 3; i++) {
            writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
            writes[i].dstSet = matvec_sets[s]; writes[i].dstBinding = i;
            writes[i].descriptorCount = 1;
            writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
            writes[i].pBufferInfo = &dbi[i];
        }
        vkUpdateDescriptorSets(dev, 3, writes, 0, NULL);
    }
    {
        VkDescriptorSetAllocateInfo dsai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
        dsai.descriptorPool = dpool; dsai.descriptorSetCount = 1;
        dsai.pSetLayouts = &elem_dlayout;
        CHECK(vkAllocateDescriptorSets(dev, &dsai, &elem_set));
        VkDescriptorBufferInfo dbi[2] = {
            {bact, 0, ACT_FLOATS * 4}, {bnorm, 0, 1536 * 4},
        };
        VkWriteDescriptorSet writes[2];
        for (int i = 0; i < 2; i++) {
            writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
            writes[i].dstSet = elem_set; writes[i].dstBinding = i;
            writes[i].descriptorCount = 1;
            writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
            writes[i].pBufferInfo = &dbi[i];
        }
        vkUpdateDescriptorSets(dev, 2, writes, 0, NULL);
    }
    VkCommandPoolCreateInfo cpoci = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpoci.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    cpoci.queueFamilyIndex = qfam;
    VkCommandPool cpool; CHECK(vkCreateCommandPool(dev, &cpoci, NULL, &cpool));
    VkCommandBufferAllocateInfo cbai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cbai.commandPool = cpool; cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cbai.commandBufferCount = 1;
    VkCommandBuffer cmd; CHECK(vkAllocateCommandBuffers(dev, &cbai, &cmd));
    VkFenceCreateInfo fci = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VkFence fence; CHECK(vkCreateFence(dev, &fci, NULL, &fence));
    double t_rec = now_ms();
    VkCommandBufferBeginInfo begin = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    CHECK(vkBeginCommandBuffer(cmd, &begin));
    int dispatch_count = 0;
    if (is_full) {
        dispatch_elem(cmd, 3, 768, S_XINIT, 0, S_X, 0); barrier(cmd);
        dispatch_elem(cmd, 0, 768, S_X, 0, S_H, 0); barrier(cmd);
        if (is_fused) {
            dispatch_matvec(cmd, 0, 2304, 768, 0);
        } else {
            dispatch_matvec(cmd, 0, 768, 768, 0);
            dispatch_matvec(cmd, 1, 768, 768, 589824);
            dispatch_matvec(cmd, 2, 768, 768, 1179648);
        }
        barrier(cmd);
        dispatch_matvec(cmd, 3, 768, 768, 1769472); barrier(cmd);
        dispatch_elem(cmd, 1, 768, S_X, S_ATTN, S_X, 0); barrier(cmd);
        dispatch_elem(cmd, 3, 768, S_X, 0, S_X1, 0);
        dispatch_elem(cmd, 0, 768, S_X, 0, S_H, 768); barrier(cmd);
        if (is_fused) {
            dispatch_matvec(cmd, 4, 4096, 768, 2359296);
        } else {
            dispatch_matvec(cmd, 4, 2048, 768, 2359296);
            dispatch_matvec(cmd, 5, 2048, 768, 3932160);
        }
        barrier(cmd);
        dispatch_elem(cmd, 2, 2048, S_GATE, S_UP, S_ACT, 0); barrier(cmd);
        dispatch_matvec(cmd, 6, 768, 2048, 5505024); barrier(cmd);
        dispatch_elem(cmd, 1, 768, S_X, S_DOWN, S_X, 0);
        dispatch_count = is_fused ? 11 : 14;
    } else if (is_elem) {
        dispatch_elem(cmd, 3, 768, S_XINIT, 0, S_X, 0); barrier(cmd);
        dispatch_elem(cmd, 0, 768, S_X, 0, S_H, 0); barrier(cmd);
        dispatch_elem(cmd, 1, 768, S_X, S_ATTN, S_X, 0); barrier(cmd);
        dispatch_elem(cmd, 3, 768, S_X, 0, S_X1, 0);
        dispatch_elem(cmd, 0, 768, S_X, 0, S_H, 768); barrier(cmd);
        dispatch_elem(cmd, 2, 2048, S_GATE, S_UP, S_ACT, 0); barrier(cmd);
        dispatch_elem(cmd, 1, 768, S_X, S_DOWN, S_X, 0);
        dispatch_count = 7;
    } else if (is_matvec || is_matvec_nb) {
        dispatch_matvec(cmd, 0, 768, 768, 0);
        dispatch_matvec(cmd, 1, 768, 768, 589824);
        dispatch_matvec(cmd, 2, 768, 768, 1179648);
        if (is_matvec) barrier(cmd);
        dispatch_matvec(cmd, 3, 768, 768, 1769472);
        if (is_matvec) barrier(cmd);
        dispatch_matvec(cmd, 4, 2048, 768, 2359296);
        dispatch_matvec(cmd, 5, 2048, 768, 3932160);
        if (is_matvec) barrier(cmd);
        dispatch_matvec(cmd, 6, 768, 2048, 5505024);
        if (is_matvec) barrier(cmd);
        dispatch_count = 7;
    }
    CHECK(vkEndCommandBuffer(cmd));
    printf("LAYER0_RECORD mode=%s ms=%.3f dispatches=%d\n",
           mode, now_ms() - t_rec, dispatch_count);
    double ms;
    for (int rep = 0; rep <= reps; rep++) {
        CHECK(vkResetFences(dev, 1, &fence));
        VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
        si.commandBufferCount = 1; si.pCommandBuffers = &cmd;
        double t0 = now_ms();
        CHECK(vkQueueSubmit(queue, 1, &si, fence));
        CHECK(vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX));
        ms = now_ms() - t0;
        if (rep == 0 && !is_full) {
            printf("DIAG_MODE %s warmup_ms=%.3f\n", mode, ms);
        } else if (rep == 0) {
            double overall = 0, e;
            e = compare_slot(dir, act, S_Q, 768, "q"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_K, 768, "k"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_V, 768, "v"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_ATTN, 768, "attn"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_X1, 768, "x1"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_H, 768, "h2"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_GATE, 2048, "gate"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_UP, 2048, "up"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_ACT, 2048, "act"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_DOWN, 768, "down"); if (e > overall) overall = e;
            e = compare_slot(dir, act, S_X, 768, "x2"); if (e > overall) overall = e;
            printf("FULL_LAYER0_OVERALL_MAX_ABS_ERR %.8f warmup_ms=%.3f\n", overall, ms);
            if (overall >= 0.001) { fflush(stdout); _Exit(3); }
        } else if (rep == 1) {
            double total = ms;
            for (int r = 1; r < reps; r++) {
                CHECK(vkResetFences(dev, 1, &fence));
                VkSubmitInfo si2 = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
                si2.commandBufferCount = 1; si2.pCommandBuffers = &cmd;
                double t1 = now_ms();
                CHECK(vkQueueSubmit(queue, 1, &si2, fence));
                CHECK(vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX));
                total += now_ms() - t1;
            }
            printf("LAYER0_TIME mode=%s reps=%d ms_per_layer=%.3f\n",
                   mode, reps, total / reps);
            break;
        }
    }
    fflush(stdout);
    vkDeviceWaitIdle(dev);
    _Exit(0);
}
