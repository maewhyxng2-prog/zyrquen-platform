#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#include <math.h>
#include <unistd.h>
#include <vulkan/vulkan.h>
#define CHECK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "VK_ERROR %d at line %d\n", r_, __LINE__); return 1; } } while (0)
static VkDevice dev; static VkQueue queue; static VkPipeline vkpipe;
static VkPipelineLayout layout; static VkDescriptorSet dset;
static uint64_t cap4;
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
static void dispatch_barrier(VkCommandBuffer cmd) {
    VkMemoryBarrier bar = {VK_STRUCTURE_TYPE_MEMORY_BARRIER};
    bar.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    bar.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
        VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &bar, 0, NULL, 0, NULL);
}
static void record_one(VkCommandBuffer cmd, uint32_t rows, uint32_t cols, uint32_t woffset) {
    uint32_t pc[3] = {rows, cols, woffset};
    vkCmdPushConstants(cmd, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), pc);
    vkCmdDispatch(cmd, rows, 1, 1);
}
static int record_chain(VkCommandBuffer cmd, int layers, int head,
                        uint32_t *last_off, uint32_t *last_rows, uint32_t *last_cols,
                        int *ndispatch, double *flops) {
    static const uint32_t shapes[7][2] = {
        {768,768},{768,768},{768,768},{768,768},
        {2048,768},{2048,768},{768,2048}
    };
    VkCommandBufferBeginInfo begin = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    CHECK(vkBeginCommandBuffer(cmd, &begin));
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, vkpipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1, &dset, 0, NULL);
    uint64_t offset = 0; int total = layers * 7 + (head ? 1 : 0); int done = 0;
    *flops = 0;
    for (int layer = 0; layer < layers; layer++) {
        for (int s = 0; s < 7; s++) {
            uint32_t rows = shapes[s][0], cols = shapes[s][1];
            uint64_t need = (uint64_t)rows * cols / 4;
            if (offset + need > cap4) offset = 0;
            record_one(cmd, rows, cols, (uint32_t)offset);
            *last_off = (uint32_t)offset; *last_rows = rows; *last_cols = cols;
            offset += need; *flops += 2.0 * rows * cols; done++;
            if (done < total) dispatch_barrier(cmd);
        }
    }
    if (head) {
        uint32_t rows = 258, cols = 768;
        uint64_t need = (uint64_t)rows * cols / 4;
        if (offset + need > cap4) offset = 0;
        record_one(cmd, rows, cols, (uint32_t)offset);
        *last_off = (uint32_t)offset; *last_rows = rows; *last_cols = cols;
        *flops += 2.0 * rows * cols; done++;
    }
    *ndispatch = done;
    CHECK(vkEndCommandBuffer(cmd));
    return 0;
}
static int submit_timed(VkCommandBuffer cmd, VkFence fence, double *ms) {
    CHECK(vkResetFences(dev, 1, &fence));
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
    si.commandBufferCount = 1; si.pCommandBuffers = &cmd;
    double t0 = now_ms();
    CHECK(vkQueueSubmit(queue, 1, &si, fence));
    CHECK(vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX));
    *ms = now_ms() - t0;
    return 0;
}
static double verify_last(const float *weight, const float *vec, const float *out,
                          uint32_t off4, uint32_t rows, uint32_t cols) {
    double max_err = 0;
    const float *base = weight + (uint64_t)off4 * 4;
    for (uint32_t r = 0; r < rows; r++) {
        double acc = 0;
        const float *row = base + (uint64_t)r * cols;
        for (uint32_t c = 0; c < cols; c++) acc += (double)row[c] * vec[c];
        double e = fabs(acc - out[r]);
        if (e > max_err) max_err = e;
    }
    return max_err;
}
int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: %s shader.spv [weight_mb] [tokens]\n", argv[0]); return 2; }
    uint64_t weight_mb = argc > 2 ? strtoull(argv[2], NULL, 10) : 256;
    int tokens = argc > 3 ? atoi(argv[3]) : 20;
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "zyrquen-chain"; app.apiVersion = VK_API_VERSION_1_3;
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
    uint64_t weight_floats = weight_mb * 1024 * 1024 / 4;
    cap4 = weight_floats / 4;
    VkBuffer bw, bv, bo; VkDeviceMemory mw, mv, mo; void *pw, *pv, *po;
    if (make_buffer(pd, weight_floats * 4, &bw, &mw, &pw)) return 1;
    if (make_buffer(pd, 2048 * 4, &bv, &mv, &pv)) return 1;
    if (make_buffer(pd, 2048 * 4, &bo, &mo, &po)) return 1;
    float *weight = pw, *vec = pv, *out = po;
    double t_fill = now_ms();
    for (uint64_t i = 0; i < weight_floats; i++)
        weight[i] = (float)((int)(i % 101) - 50) / 100.0f;
    for (int i = 0; i < 2048; i++) vec[i] = (float)((i % 89) - 44) / 100.0f;
    memset(out, 0, 2048 * 4);
    printf("WEIGHT_BUFFER_MB %llu fill_ms=%.1f\n",
           (unsigned long long)weight_mb, now_ms() - t_fill);
    VkDescriptorSetLayoutBinding binds[3];
    for (int i = 0; i < 3; i++) {
        binds[i] = (VkDescriptorSetLayoutBinding){0};
        binds[i].binding = i; binds[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        binds[i].descriptorCount = 1; binds[i].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
    }
    VkDescriptorSetLayoutCreateInfo dlci = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    dlci.bindingCount = 3; dlci.pBindings = binds;
    VkDescriptorSetLayout dlayout;
    CHECK(vkCreateDescriptorSetLayout(dev, &dlci, NULL, &dlayout));
    VkPushConstantRange pcr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, 12};
    VkPipelineLayoutCreateInfo plci = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.setLayoutCount = 1; plci.pSetLayouts = &dlayout;
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &pcr;
    CHECK(vkCreatePipelineLayout(dev, &plci, NULL, &layout));
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("shader"); return 1; }
    fseek(f, 0, SEEK_END); long spv_size = ftell(f); fseek(f, 0, SEEK_SET);
    void *spv = malloc(spv_size);
    if (fread(spv, 1, spv_size, f) != (size_t)spv_size) return 1;
    fclose(f);
    VkShaderModuleCreateInfo smci = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    smci.codeSize = spv_size; smci.pCode = spv;
    VkShaderModule shader; CHECK(vkCreateShaderModule(dev, &smci, NULL, &shader));
    VkComputePipelineCreateInfo cpci = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    cpci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    cpci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    cpci.stage.module = shader; cpci.stage.pName = "main";
    cpci.layout = layout;
    CHECK(vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, &vkpipe));
    VkDescriptorPoolSize dps = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 3};
    VkDescriptorPoolCreateInfo dpci = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    dpci.maxSets = 1; dpci.poolSizeCount = 1; dpci.pPoolSizes = &dps;
    VkDescriptorPool dpool; CHECK(vkCreateDescriptorPool(dev, &dpci, NULL, &dpool));
    VkDescriptorSetAllocateInfo dsai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    dsai.descriptorPool = dpool; dsai.descriptorSetCount = 1; dsai.pSetLayouts = &dlayout;
    CHECK(vkAllocateDescriptorSets(dev, &dsai, &dset));
    VkBuffer bufs[3] = {bw, bv, bo};
    VkDeviceSize sizes[3] = {weight_floats * 4, 2048 * 4, 2048 * 4};
    VkDescriptorBufferInfo dbi[3]; VkWriteDescriptorSet writes[3];
    for (int i = 0; i < 3; i++) {
        dbi[i] = (VkDescriptorBufferInfo){bufs[i], 0, sizes[i]};
        writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        writes[i].dstSet = dset; writes[i].dstBinding = i; writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = &dbi[i];
    }
    vkUpdateDescriptorSets(dev, 3, writes, 0, NULL);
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
    uint32_t last_off, last_rows, last_cols; int ndisp; double flops, ms;
    double t_rec = now_ms();
    if (record_chain(cmd, 28, 1, &last_off, &last_rows, &last_cols, &ndisp, &flops)) return 1;
    printf("TOKEN_RECORD_MS %.3f dispatches=%d\n", now_ms() - t_rec, ndisp);
    if (submit_timed(cmd, fence, &ms)) return 1;
    double err = verify_last(weight, vec, out, last_off, last_rows, last_cols);
    double total = 0;
    for (int i = 0; i < tokens; i++) {
        if (submit_timed(cmd, fence, &ms)) return 1;
        total += ms;
    }
    double token_ms = total / tokens;
    printf("CHAIN_TOKEN dispatches=%d tokens=%d ms_per_token=%.3f gflops=%.3f "
           "last_shape=%ux%u max_abs_err=%.8f\n",
           ndisp, tokens, token_ms, flops / (token_ms / 1000.0) / 1e9,
           last_rows, last_cols, err);
    CHECK(vkResetCommandBuffer(cmd, 0));
    if (record_chain(cmd, 1, 0, &last_off, &last_rows, &last_cols, &ndisp, &flops)) return 1;
    if (submit_timed(cmd, fence, &ms)) return 1;
    err = verify_last(weight, vec, out, last_off, last_rows, last_cols);
    total = 0;
    for (int i = 0; i < 200; i++) {
        if (submit_timed(cmd, fence, &ms)) return 1;
        total += ms;
    }
    double layer_ms = total / 200.0;
    printf("CHAIN_LAYER dispatches=%d reps=200 ms_per_layer=%.3f gflops=%.3f "
           "last_shape=%ux%u max_abs_err=%.8f\n",
           ndisp, layer_ms, flops / (layer_ms / 1000.0) / 1e9,
           last_rows, last_cols, err);
    static const uint32_t shapes[7][2] = {
        {768,768},{768,768},{768,768},{768,768},
        {2048,768},{2048,768},{768,2048}
    };
    total = 0; int per_tokens = 2;
    for (int t = 0; t < per_tokens; t++) {
        for (int layer = 0; layer < 28; layer++) {
            for (int s = 0; s < 7; s++) {
                CHECK(vkResetCommandBuffer(cmd, 0));
                VkCommandBufferBeginInfo begin = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
                CHECK(vkBeginCommandBuffer(cmd, &begin));
                vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, vkpipe);
                vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE,
                                        layout, 0, 1, &dset, 0, NULL);
                record_one(cmd, shapes[s][0], shapes[s][1], 0);
                CHECK(vkEndCommandBuffer(cmd));
                if (submit_timed(cmd, fence, &ms)) return 1;
                total += ms;
            }
        }
        CHECK(vkResetCommandBuffer(cmd, 0));
        VkCommandBufferBeginInfo begin = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        CHECK(vkBeginCommandBuffer(cmd, &begin));
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, vkpipe);
        vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE,
                                layout, 0, 1, &dset, 0, NULL);
        record_one(cmd, 258, 768, 0);
        CHECK(vkEndCommandBuffer(cmd));
        if (submit_timed(cmd, fence, &ms)) return 1;
        total += ms;
    }
    printf("CHAIN_PER_DISPATCH tokens=%d ms_per_token=%.3f\n",
           per_tokens, total / per_tokens);
    fflush(stdout);
    vkDeviceWaitIdle(dev);
    _Exit(0);
}
