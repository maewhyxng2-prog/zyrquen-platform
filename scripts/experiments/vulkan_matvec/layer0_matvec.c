#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <unistd.h>
#include <vulkan/vulkan.h>
#define CHECK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "VK_ERROR %d at line %d\n", r_, __LINE__); return 1; } } while (0)
static VkDevice dev; static VkQueue queue; static VkPipeline vkpipe;
static VkPipelineLayout layout; static VkDescriptorSet dset;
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
typedef struct { const char *name; uint32_t rows, cols, woffset;
                 const char *input, *ref; } Op;
int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: %s shader.spv ref_dir\n", argv[0]); return 2; }
    const char *dir = argv[2];
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "zyrquen-layer0"; app.apiVersion = VK_API_VERSION_1_3;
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
    VkBuffer bw, bv, bo; VkDeviceMemory mw, mv, mo; void *pw, *pv, *po;
    if (make_buffer(pd, weight_floats * 4, &bw, &mw, &pw)) return 1;
    if (make_buffer(pd, 2048 * 4, &bv, &mv, &pv)) return 1;
    if (make_buffer(pd, 2048 * 4, &bo, &mo, &po)) return 1;
    float *vec = pv, *out = po;
    if (read_floats(dir, "weights", pw, weight_floats)) return 1;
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
    Op ops[7] = {
        {"q", 768, 768, 0, "h1", "q"},
        {"k", 768, 768, 589824, "h1", "k"},
        {"v", 768, 768, 1179648, "h1", "v"},
        {"o", 768, 768, 1769472, "y", "attn"},
        {"gate", 2048, 768, 2359296, "h2", "gate"},
        {"up", 2048, 768, 3932160, "h2", "up"},
        {"down", 768, 2048, 5505024, "act", "down"},
    };
    double overall_max = 0;
    float *ref = malloc(2048 * 4);
    for (int i = 0; i < 7; i++) {
        Op *op = &ops[i];
        memset(vec, 0, 2048 * 4); memset(out, 0, 2048 * 4);
        if (read_floats(dir, op->input, vec, op->cols)) return 1;
        if (read_floats(dir, op->ref, ref, op->rows)) return 1;
        CHECK(vkResetCommandBuffer(cmd, 0));
        VkCommandBufferBeginInfo begin = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        CHECK(vkBeginCommandBuffer(cmd, &begin));
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, vkpipe);
        vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1, &dset, 0, NULL);
        uint32_t pc[3] = {op->rows, op->cols, op->woffset / 4};
        vkCmdPushConstants(cmd, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), pc);
        vkCmdDispatch(cmd, op->rows, 1, 1);
        CHECK(vkEndCommandBuffer(cmd));
        CHECK(vkResetFences(dev, 1, &fence));
        VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
        si.commandBufferCount = 1; si.pCommandBuffers = &cmd;
        CHECK(vkQueueSubmit(queue, 1, &si, fence));
        CHECK(vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX));
        double max_err = 0, sum_err = 0, ref_sq = 0;
        for (uint32_t r = 0; r < op->rows; r++) {
            double e = fabs((double)out[r] - ref[r]);
            if (e > max_err) max_err = e;
            sum_err += e; ref_sq += (double)ref[r] * ref[r];
        }
        if (max_err > overall_max) overall_max = max_err;
        printf("REAL_LAYER0_MATVEC %s %ux%u max_abs_err=%.8f mean_abs_err=%.8f ref_rms=%.6f\n",
               op->name, op->rows, op->cols, max_err, sum_err / op->rows,
               sqrt(ref_sq / op->rows));
    }
    printf("REAL_LAYER0_MATVEC_OVERALL_MAX_ABS_ERR %.8f\n", overall_max);
    fflush(stdout);
    vkDeviceWaitIdle(dev);
    _Exit(overall_max < 0.001 ? 0 : 3);
}
