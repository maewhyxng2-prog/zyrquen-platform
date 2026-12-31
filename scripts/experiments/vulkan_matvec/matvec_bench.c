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
static uint32_t ROWS, COLS, GROUPS;
static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}
static int find_mem(VkPhysicalDevice pd, uint32_t bits, VkMemoryPropertyFlags want, uint32_t *out) {
    VkPhysicalDeviceMemoryProperties mp; vkGetPhysicalDeviceMemoryProperties(pd, &mp);
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) { *out = i; return 0; }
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
    if (find_mem(pd, req.memoryTypeBits,
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT, &type)) {
        fprintf(stderr, "NO_HOST_COHERENT_MEMORY\n"); return 1;
    }
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = req.size; ai.memoryTypeIndex = type;
    CHECK(vkAllocateMemory(dev, &ai, NULL, mem));
    CHECK(vkBindBufferMemory(dev, *buf, *mem, 0));
    CHECK(vkMapMemory(dev, *mem, 0, size, 0, mapped));
    return 0;
}
static int record_cmd(VkCommandBuffer cmd, uint32_t reps) {
    VkCommandBufferBeginInfo begin = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    CHECK(vkBeginCommandBuffer(cmd, &begin));
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, vkpipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1, &dset, 0, NULL);
    uint32_t pc[2] = {ROWS, COLS};
    vkCmdPushConstants(cmd, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), pc);
    uint32_t groups = GROUPS;
    for (uint32_t i = 0; i < reps; i++) {
        vkCmdDispatch(cmd, groups, 1, 1);
        if (i + 1 < reps) {
            VkMemoryBarrier bar = {VK_STRUCTURE_TYPE_MEMORY_BARRIER};
            bar.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
            bar.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
            vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &bar, 0, NULL, 0, NULL);
        }
    }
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
int main(int argc, char **argv) {
    if (argc < 5 || argc > 6) { fprintf(stderr, "usage: %s shader.spv rows cols reps [groups]\n", argv[0]); return 2; }
    ROWS = (uint32_t)atoi(argv[2]); COLS = (uint32_t)atoi(argv[3]);
    uint32_t reps = (uint32_t)atoi(argv[4]);
    GROUPS = argc == 6 ? (uint32_t)atoi(argv[5]) : (ROWS + 255) / 256;
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "zyrquen-matvec"; app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    VkInstance inst; CHECK(vkCreateInstance(&ici, NULL, &inst));
    uint32_t ndev = 0; CHECK(vkEnumeratePhysicalDevices(inst, &ndev, NULL));
    VkPhysicalDevice *pds = malloc(ndev * sizeof(*pds));
    CHECK(vkEnumeratePhysicalDevices(inst, &ndev, pds));
    VkPhysicalDevice pd = pds[0]; VkPhysicalDeviceProperties props;
    for (uint32_t i = 0; i < ndev; i++) {
        vkGetPhysicalDeviceProperties(pds[i], &props);
        if (props.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ||
            props.deviceType == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU) { pd = pds[i]; break; }
    }
    vkGetPhysicalDeviceProperties(pd, &props);
    printf("DEVICE %s type=%d api=%u.%u.%u\n", props.deviceName, props.deviceType,
        VK_VERSION_MAJOR(props.apiVersion), VK_VERSION_MINOR(props.apiVersion),
        VK_VERSION_PATCH(props.apiVersion));
    uint32_t nqf = 0; vkGetPhysicalDeviceQueueFamilyProperties(pd, &nqf, NULL);
    VkQueueFamilyProperties *qfs = malloc(nqf * sizeof(*qfs));
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &nqf, qfs);
    uint32_t qfam = UINT32_MAX;
    for (uint32_t i = 0; i < nqf; i++)
        if (qfs[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { qfam = i; break; }
    if (qfam == UINT32_MAX) { fprintf(stderr, "NO_COMPUTE_QUEUE\n"); return 1; }
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = qfam; qci.queueCount = 1; qci.pQueuePriorities = &prio;
    VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci;
    CHECK(vkCreateDevice(pd, &dci, NULL, &dev));
    vkGetDeviceQueue(dev, qfam, 0, &queue);
    VkBuffer bmat, bvec, bout; VkDeviceMemory mmat, mvec, mout;
    void *pmat, *pvec, *pout;
    if (make_buffer(pd, (VkDeviceSize)ROWS * COLS * 4, &bmat, &mmat, &pmat)) return 1;
    if (make_buffer(pd, (VkDeviceSize)COLS * 4, &bvec, &mvec, &pvec)) return 1;
    if (make_buffer(pd, (VkDeviceSize)ROWS * 4, &bout, &mout, &pout)) return 1;
    float *mat = pmat, *vec = pvec, *out = pout;
    for (uint64_t i = 0; i < (uint64_t)ROWS * COLS; i++)
        mat[i] = (float)((int)((i * 37) % 101) - 50) / 100.0f;
    for (uint32_t i = 0; i < COLS; i++)
        vec[i] = (float)((int)((i * 17) % 89) - 44) / 100.0f;
    memset(out, 0, ROWS * 4);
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
    VkPushConstantRange pcr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, 8};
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
    VkBuffer bufs[3] = {bmat, bvec, bout};
    VkDeviceSize sizes[3] = {(VkDeviceSize)ROWS * COLS * 4, (VkDeviceSize)COLS * 4, (VkDeviceSize)ROWS * 4};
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
    double ms;
    if (record_cmd(cmd, 10) || submit_timed(cmd, fence, &ms)) return 1;
    CHECK(vkResetCommandBuffer(cmd, 0));
    if (record_cmd(cmd, reps) || submit_timed(cmd, fence, &ms)) return 1;
    double batched_ms = ms / reps;
    double single_total = 0;
    for (int i = 0; i < 100; i++) {
        CHECK(vkResetCommandBuffer(cmd, 0));
        if (record_cmd(cmd, 1) || submit_timed(cmd, fence, &ms)) return 1;
        single_total += ms;
    }
    double single_ms = single_total / 100.0;
    float *ref = malloc(ROWS * 4);
    uint32_t cpu_reps = reps > 20 ? 20 : reps;
    volatile float sink = 0;
    double t0 = now_ms();
    for (uint32_t rep = 0; rep < cpu_reps; rep++) {
        for (uint32_t r = 0; r < ROWS; r++) {
            float acc = 0;
            const float *row = mat + (uint64_t)r * COLS;
            for (uint32_t c = 0; c < COLS; c++) acc += row[c] * vec[c];
            ref[r] = acc;
        }
        sink += ref[rep % ROWS];
    }
    double cpu_ms = (now_ms() - t0) / cpu_reps;
    double max_err = 0, checksum = 0;
    for (uint32_t r = 0; r < ROWS; r++) {
        double e = fabs((double)out[r] - ref[r]);
        if (e > max_err) max_err = e;
        checksum += out[r];
    }
    double flops = 2.0 * ROWS * COLS;
    printf("GPU_BENCH rows=%u cols=%u reps=%u batched_ms=%.6f batched_gflops=%.3f "
           "single_ms=%.6f cpu_c_ms=%.6f cpu_c_gflops=%.3f max_abs_err=%.8f checksum=%.6f sink=%.3f\n",
        ROWS, COLS, reps, batched_ms, flops / (batched_ms / 1000.0) / 1e9,
        single_ms, cpu_ms, flops / (cpu_ms / 1000.0) / 1e9, max_err, checksum, sink);
    fflush(stdout);
    vkDeviceWaitIdle(dev);
    _Exit(0);
}
