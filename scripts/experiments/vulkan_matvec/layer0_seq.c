#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>
#include <vulkan/vulkan.h>

#define T 34
#define CAP 64
static VkDevice dev;
static VkPhysicalDevice phys;
static void die(const char *m) { fprintf(stderr, "FAIL %s\n", m); exit(1); }
static uint32_t mem_type(uint32_t bits, VkMemoryPropertyFlags want) {
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(phys, &mp);
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) return i;
    die("memory type"); return 0;
}
static void make_buffer(VkDeviceSize size, VkBuffer *buf, VkDeviceMemory *mem, void **mapped) {
    VkBufferCreateInfo bi = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bi.size = size; bi.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    bi.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    if (vkCreateBuffer(dev, &bi, NULL, buf)) die("create buffer");
    VkMemoryRequirements req; vkGetBufferMemoryRequirements(dev, *buf, &req);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = req.size;
    ai.memoryTypeIndex = mem_type(req.memoryTypeBits,
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    if (vkAllocateMemory(dev, &ai, NULL, mem)) die("alloc memory");
    vkBindBufferMemory(dev, *buf, *mem, 0);
    vkMapMemory(dev, *mem, 0, size, 0, mapped);
}
static void read_file(const char *dir, const char *name, void *dst, size_t size) {
    char path[1024]; snprintf(path, sizeof(path), "%s/%s.bin", dir, name);
    FILE *f = fopen(path, "rb"); if (!f) die(path);
    if (fread(dst, 1, size, f) != size) die("short read");
    fclose(f);
}
static double compare(const char *dir, const char *name, float *got, size_t count) {
    float *ref = malloc(count * 4);
    read_file(dir, name, ref, count * 4);
    double mx = 0, mean = 0;
    for (size_t i = 0; i < count; i++) {
        double e = fabs((double)got[i] - ref[i]);
        if (e > mx) mx = e;
        mean += e;
    }
    printf("SEQ_GPU %s max_abs_err=%.8f mean_abs_err=%.8f\n", name, mx, mean / count);
    free(ref); return mx;
}
static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}
int main(int argc, char **argv) {
    if (argc < 4) die("usage: layer0_seq shader.spv ref_dir reps");
    const char *spv_path = argv[1], *ref = argv[2];
    int reps = atoi(argv[3]);
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    VkInstance inst; if (vkCreateInstance(&ici, NULL, &inst)) die("instance");
    uint32_t ndev = 0; vkEnumeratePhysicalDevices(inst, &ndev, NULL);
    VkPhysicalDevice *devs = malloc(ndev * sizeof(*devs));
    vkEnumeratePhysicalDevices(inst, &ndev, devs);
    phys = devs[0];
    for (uint32_t i = 0; i < ndev; i++) {
        VkPhysicalDeviceProperties pr; vkGetPhysicalDeviceProperties(devs[i], &pr);
        if (pr.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU) { phys = devs[i]; break; }
    }
    VkPhysicalDeviceProperties props; vkGetPhysicalDeviceProperties(phys, &props);
    printf("DEVICE %s type=%d\n", props.deviceName, props.deviceType);
    uint32_t nq = 0; vkGetPhysicalDeviceQueueFamilyProperties(phys, &nq, NULL);
    VkQueueFamilyProperties *qf = malloc(nq * sizeof(*qf));
    vkGetPhysicalDeviceQueueFamilyProperties(phys, &nq, qf);
    uint32_t qfam = 0;
    for (uint32_t i = 0; i < nq; i++) if (qf[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { qfam = i; break; }
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = qfam; qci.queueCount = 1; qci.pQueuePriorities = &prio;
    VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci;
    if (vkCreateDevice(phys, &dci, NULL, &dev)) die("device");
    VkQueue queue; vkGetDeviceQueue(dev, qfam, 0, &queue);

    const char *names[10] = {"q_raw","k_raw","v","cos","sin","q_rope","k_rope","kc","vc","attn"};
    size_t counts[10] = {T*768,T*768,T*768,T*64,T*64,T*768,T*768,6*CAP*128,6*CAP*128,T*768};
    VkBuffer bufs[10]; VkDeviceMemory mems[10]; void *mapped[10];
    for (int i = 0; i < 10; i++) {
        make_buffer(counts[i] * 4, &bufs[i], &mems[i], &mapped[i]);
        memset(mapped[i], 0, counts[i] * 4);
        if (i < 5) read_file(ref, names[i], mapped[i], counts[i] * 4);
    }
    VkDescriptorSetLayoutBinding binds[10];
    for (int i = 0; i < 10; i++) {
        binds[i] = (VkDescriptorSetLayoutBinding){i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT, NULL};
    }
    VkDescriptorSetLayoutCreateInfo slci = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    slci.bindingCount = 10; slci.pBindings = binds;
    VkDescriptorSetLayout set_layout;
    vkCreateDescriptorSetLayout(dev, &slci, NULL, &set_layout);
    VkPushConstantRange pcr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, 12};
    VkPipelineLayoutCreateInfo plci = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.setLayoutCount = 1; plci.pSetLayouts = &set_layout;
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &pcr;
    VkPipelineLayout pipe_layout; vkCreatePipelineLayout(dev, &plci, NULL, &pipe_layout);

    FILE *sf = fopen(spv_path, "rb"); if (!sf) die("shader file");
    fseek(sf, 0, SEEK_END); long spv_size = ftell(sf); fseek(sf, 0, SEEK_SET);
    void *spv = malloc(spv_size); if (fread(spv, 1, spv_size, sf) != (size_t)spv_size) die("shader read");
    fclose(sf);
    VkShaderModuleCreateInfo smci = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    smci.codeSize = spv_size; smci.pCode = spv;
    VkShaderModule shader; vkCreateShaderModule(dev, &smci, NULL, &shader);
    VkPipelineShaderStageCreateInfo stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO};
    stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; stage.module = shader; stage.pName = "main";
    VkComputePipelineCreateInfo cpci = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    cpci.stage = stage; cpci.layout = pipe_layout;
    VkPipeline pipe; if (vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, &pipe)) die("pipeline");

    VkDescriptorPoolSize pool_size = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 10};
    VkDescriptorPoolCreateInfo dpci = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    dpci.maxSets = 1; dpci.poolSizeCount = 1; dpci.pPoolSizes = &pool_size;
    VkDescriptorPool pool; vkCreateDescriptorPool(dev, &dpci, NULL, &pool);
    VkDescriptorSetAllocateInfo dsai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    dsai.descriptorPool = pool; dsai.descriptorSetCount = 1; dsai.pSetLayouts = &set_layout;
    VkDescriptorSet set; vkAllocateDescriptorSets(dev, &dsai, &set);
    VkDescriptorBufferInfo infos[10]; VkWriteDescriptorSet writes[10];
    for (int i = 0; i < 10; i++) {
        infos[i] = (VkDescriptorBufferInfo){bufs[i], 0, counts[i] * 4};
        writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        writes[i].dstSet = set; writes[i].dstBinding = i; writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER; writes[i].pBufferInfo = &infos[i];
    }
    vkUpdateDescriptorSets(dev, 10, writes, 0, NULL);

    VkCommandPoolCreateInfo cpoci = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpoci.queueFamilyIndex = qfam;
    VkCommandPool cmdpool; vkCreateCommandPool(dev, &cpoci, NULL, &cmdpool);
    VkCommandBufferAllocateInfo cbai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cbai.commandPool = cmdpool; cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY; cbai.commandBufferCount = 1;
    VkCommandBuffer cmd; vkAllocateCommandBuffers(dev, &cbai, &cmd);
    VkCommandBufferBeginInfo cbbi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    double record0 = now_ms();
    vkBeginCommandBuffer(cmd, &cbbi);
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipe_layout, 0, 1, &set, 0, NULL);
    struct { uint32_t mode, seq_len, capacity; } push = {0, T, CAP};
    VkMemoryBarrier barrier = {VK_STRUCTURE_TYPE_MEMORY_BARRIER};
    barrier.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    barrier.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
    for (int r = 0; r < reps; r++) {
        push.mode = 0; vkCmdPushConstants(cmd, pipe_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 12, &push);
        vkCmdDispatch(cmd, (T * 384 + 127) / 128, 1, 1);
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                             0, 1, &barrier, 0, NULL, 0, NULL);
        push.mode = 1; vkCmdPushConstants(cmd, pipe_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 12, &push);
        vkCmdDispatch(cmd, (T * 768 + 127) / 128, 1, 1);
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                             0, 1, &barrier, 0, NULL, 0, NULL);
        push.mode = 2; vkCmdPushConstants(cmd, pipe_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 12, &push);
        vkCmdDispatch(cmd, T * 6, 1, 1);
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                             0, 1, &barrier, 0, NULL, 0, NULL);
    }
    vkEndCommandBuffer(cmd);
    double record_ms = now_ms() - record0;
    VkFenceCreateInfo fci = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VkFence fence; vkCreateFence(dev, &fci, NULL, &fence);
    VkSubmitInfo submit = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
    submit.commandBufferCount = 1; submit.pCommandBuffers = &cmd;
    double t0 = now_ms();
    vkQueueSubmit(queue, 1, &submit, fence);
    vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX);
    double elapsed = now_ms() - t0;
    printf("SEQ_RECORD reps=%d ms=%.3f dispatches=%d\n", reps, record_ms, reps * 3);
    printf("SEQ_TIME reps=%d ms_per_seq=%.6f ms_per_position=%.6f\n",
           reps, elapsed / reps, elapsed / reps / T);
    double mx = 0;
    for (int i = 5; i < 10; i++) {
        double e = compare(ref, names[i], mapped[i], counts[i]);
        if (e > mx) mx = e;
    }
    printf("SEQ_OVERALL_MAX_ABS_ERR %.8f\n", mx);
    return mx > 0.00002 ? 1 : 0;
}
