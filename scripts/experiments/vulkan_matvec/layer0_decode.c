#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>
#include <vulkan/vulkan.h>
#define SEQ_T 34
#define CAP 64
enum {
    S_X_ALL = 0,
    S_X2_ALL = 26112,
    S_X = 52224,
    S_H = 52992,
    S_QKV = 53760,
    S_Q = 53760,
    S_K = 54528,
    S_V = 55296,
    S_ATTN = 56064,
    S_O = 56832,
    S_X1 = 57600,
    S_GATEUP = 58368,
    S_GATE = 58368,
    S_UP = 60416,
    S_ACT = 62464,
    S_DOWN = 64512,
    ACT_FLOATS = 65280
};
static VkDevice dev;
static VkPhysicalDevice phys;
static void die(const char *m) { fprintf(stderr, "FAIL %s\n", m); exit(1); }
static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}
typedef struct { VkBuffer buf; VkDeviceMemory mem; void *mapped; size_t size; } Buffer;
static uint32_t mem_type(uint32_t bits) {
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(phys, &mp);
    VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                 VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) return i;
    die("memory type"); return 0;
}
static void make_buffer(size_t size, Buffer *b) {
    b->size = size;
    VkBufferCreateInfo bi = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bi.size = size; bi.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    bi.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    if (vkCreateBuffer(dev, &bi, NULL, &b->buf)) die("create buffer");
    VkMemoryRequirements req; vkGetBufferMemoryRequirements(dev, b->buf, &req);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = req.size; ai.memoryTypeIndex = mem_type(req.memoryTypeBits);
    if (vkAllocateMemory(dev, &ai, NULL, &b->mem)) die("alloc memory");
    vkBindBufferMemory(dev, b->buf, b->mem, 0);
    vkMapMemory(dev, b->mem, 0, size, 0, &b->mapped);
    memset(b->mapped, 0, size);
}
static void read_into(const char *dir, const char *name, void *dst, size_t size) {
    char path[1024]; snprintf(path, sizeof(path), "%s/%s", dir, name);
    FILE *f = fopen(path, "rb"); if (!f) die(path);
    if (fread(dst, 1, size, f) != size) die("short read");
    fclose(f);
}
static double compare(const char *dir, const char *name, float *got, size_t count) {
    float *ref = malloc(count * 4);
    char file[128]; snprintf(file, sizeof(file), "%s.bin", name);
    read_into(dir, file, ref, count * 4);
    double mx = 0, mean = 0;
    for (size_t i = 0; i < count; i++) {
        double e = fabs((double)got[i] - ref[i]);
        if (e > mx) mx = e;
        mean += e;
    }
    printf("DECODE_GPU %s max_abs_err=%.8f mean_abs_err=%.8f\n", name, mx, mean / count);
    free(ref); return mx;
}
static void make_layout(int nbind, uint32_t push_bytes,
                        VkDescriptorSetLayout *dl, VkPipelineLayout *pl) {
    VkDescriptorSetLayoutBinding binds[5];
    for (int i = 0; i < nbind; i++)
        binds[i] = (VkDescriptorSetLayoutBinding){i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1,
                                                  VK_SHADER_STAGE_COMPUTE_BIT, NULL};
    VkDescriptorSetLayoutCreateInfo dlci = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    dlci.bindingCount = nbind; dlci.pBindings = binds;
    vkCreateDescriptorSetLayout(dev, &dlci, NULL, dl);
    VkPushConstantRange pcr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, push_bytes};
    VkPipelineLayoutCreateInfo plci = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.setLayoutCount = 1; plci.pSetLayouts = dl;
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &pcr;
    vkCreatePipelineLayout(dev, &plci, NULL, pl);
}
static VkPipeline make_pipeline(const char *path, VkPipelineLayout layout) {
    FILE *f = fopen(path, "rb"); if (!f) die(path);
    fseek(f, 0, SEEK_END); long size = ftell(f); fseek(f, 0, SEEK_SET);
    void *code = malloc(size);
    if (fread(code, 1, size, f) != (size_t)size) die("shader read");
    fclose(f);
    VkShaderModuleCreateInfo smci = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    smci.codeSize = size; smci.pCode = code;
    VkShaderModule shader; vkCreateShaderModule(dev, &smci, NULL, &shader);
    VkPipelineShaderStageCreateInfo stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO};
    stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; stage.module = shader; stage.pName = "main";
    VkComputePipelineCreateInfo cpci = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    cpci.stage = stage; cpci.layout = layout;
    VkPipeline pipe;
    if (vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, &pipe)) die("pipeline");
    return pipe;
}
static void write_set(VkDescriptorSet set, int n, Buffer **bufs,
                      VkDeviceSize *offsets, VkDeviceSize *ranges) {
    VkDescriptorBufferInfo infos[5]; VkWriteDescriptorSet writes[5];
    for (int i = 0; i < n; i++) {
        infos[i] = (VkDescriptorBufferInfo){bufs[i]->buf, offsets[i], ranges[i]};
        writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        writes[i].dstSet = set; writes[i].dstBinding = i; writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = &infos[i];
    }
    vkUpdateDescriptorSets(dev, n, writes, 0, NULL);
}
static VkPipelineLayout matvec_layout, elem_layout, attn_layout;
static VkPipeline matvec_pipe, elem_pipe, attn_pipe;
static VkDescriptorSet matvec_sets[4], elem_set, attn_set;
static void barrier(VkCommandBuffer cmd) {
    VkMemoryBarrier b = {VK_STRUCTURE_TYPE_MEMORY_BARRIER};
    b.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    b.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                         VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &b, 0, NULL, 0, NULL);
}
static void dispatch_matvec(VkCommandBuffer cmd, int idx, uint32_t rows,
                            uint32_t cols, uint32_t woffset_elements) {
    uint32_t pc[3] = {rows, cols, woffset_elements / 2};
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, matvec_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, matvec_layout,
                            0, 1, &matvec_sets[idx], 0, NULL);
    vkCmdPushConstants(cmd, matvec_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 12, pc);
    vkCmdDispatch(cmd, (rows + 3) / 4, 1, 1);
    barrier(cmd);
}
static void dispatch_elem(VkCommandBuffer cmd, uint32_t mode, uint32_t n,
                          uint32_t a, uint32_t b, uint32_t dst, uint32_t normoff) {
    uint32_t pc[6] = {mode, n, a, b, dst, normoff};
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, elem_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, elem_layout,
                            0, 1, &elem_set, 0, NULL);
    vkCmdPushConstants(cmd, elem_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 24, pc);
    vkCmdDispatch(cmd, mode == 0 ? 1 : (n + 255) / 256, 1, 1);
    barrier(cmd);
}
static void dispatch_attn(VkCommandBuffer cmd, uint32_t mode, uint32_t pos) {
    uint32_t pc[7] = {mode, pos, CAP, S_Q, S_K, S_V, S_ATTN};
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, attn_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, attn_layout,
                            0, 1, &attn_set, 0, NULL);
    vkCmdPushConstants(cmd, attn_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 28, pc);
    vkCmdDispatch(cmd, 6, 1, 1);
    barrier(cmd);
}
int main(int argc, char **argv) {
    if (argc < 7) die("usage: layer0_decode matvec.spv elem.spv attn.spv layer0_dir seq_dir reps");
    int reps = atoi(argv[6]);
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
    for (uint32_t i = 0; i < nq; i++)
        if (qf[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { qfam = i; break; }
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = qfam; qci.queueCount = 1; qci.pQueuePriorities = &prio;
    VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci;
    if (vkCreateDevice(phys, &dci, NULL, &dev)) die("device");
    VkQueue queue; vkGetDeviceQueue(dev, qfam, 0, &queue);

    Buffer weights, act, norm, kc, vc, cosb, sinb;
    make_buffer(7077888 * 2, &weights);
    make_buffer(ACT_FLOATS * 4, &act);
    make_buffer(1536 * 4, &norm);
    make_buffer(6 * CAP * 128 * 4, &kc);
    make_buffer(6 * CAP * 128 * 4, &vc);
    make_buffer(SEQ_T * 64 * 4, &cosb);
    make_buffer(SEQ_T * 64 * 4, &sinb);
    read_into(argv[4], "weights_fp16.bin", weights.mapped, weights.size);
    read_into(argv[5], "x.bin", (float *)act.mapped + S_X_ALL, SEQ_T * 768 * 4);
    read_into(argv[5], "norm.bin", norm.mapped, norm.size);
    read_into(argv[5], "cos.bin", cosb.mapped, cosb.size);
    read_into(argv[5], "sin.bin", sinb.mapped, sinb.size);

    VkDescriptorSetLayout matvec_dl, elem_dl, attn_dl;
    make_layout(3, 12, &matvec_dl, &matvec_layout);
    make_layout(2, 24, &elem_dl, &elem_layout);
    make_layout(5, 28, &attn_dl, &attn_layout);
    matvec_pipe = make_pipeline(argv[1], matvec_layout);
    elem_pipe = make_pipeline(argv[2], elem_layout);
    attn_pipe = make_pipeline(argv[3], attn_layout);

    VkDescriptorPoolSize dps = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 19};
    VkDescriptorPoolCreateInfo dpci = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    dpci.maxSets = 6; dpci.poolSizeCount = 1; dpci.pPoolSizes = &dps;
    VkDescriptorPool pool; vkCreateDescriptorPool(dev, &dpci, NULL, &pool);
    VkDescriptorSetLayout layouts[6] = {matvec_dl, matvec_dl, matvec_dl, matvec_dl, elem_dl, attn_dl};
    VkDescriptorSet sets[6];
    VkDescriptorSetAllocateInfo dsai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    dsai.descriptorPool = pool; dsai.descriptorSetCount = 6; dsai.pSetLayouts = layouts;
    if (vkAllocateDescriptorSets(dev, &dsai, sets)) die("descriptor sets");
    for (int i = 0; i < 4; i++) matvec_sets[i] = sets[i];
    elem_set = sets[4]; attn_set = sets[5];

    int in_off[4] = {S_H, S_ATTN, S_H, S_ACT};
    int out_off[4] = {S_QKV, S_O, S_GATEUP, S_DOWN};
    for (int i = 0; i < 4; i++) {
        Buffer *bufs[3] = {&weights, &act, &act};
        VkDeviceSize offs[3] = {0, (VkDeviceSize)in_off[i] * 4, (VkDeviceSize)out_off[i] * 4};
        VkDeviceSize ranges[3] = {weights.size, act.size - offs[1], act.size - offs[2]};
        write_set(matvec_sets[i], 3, bufs, offs, ranges);
    }
    {
        Buffer *bufs[2] = {&act, &norm};
        VkDeviceSize offs[2] = {0, 0};
        VkDeviceSize ranges[2] = {act.size, norm.size};
        write_set(elem_set, 2, bufs, offs, ranges);
    }
    {
        Buffer *bufs[5] = {&act, &kc, &vc, &cosb, &sinb};
        VkDeviceSize offs[5] = {0, 0, 0, 0, 0};
        VkDeviceSize ranges[5] = {act.size, kc.size, vc.size, cosb.size, sinb.size};
        write_set(attn_set, 5, bufs, offs, ranges);
    }

    VkCommandPoolCreateInfo cpoci = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpoci.queueFamilyIndex = qfam;
    VkCommandPool cmdpool; vkCreateCommandPool(dev, &cpoci, NULL, &cmdpool);
    VkCommandBufferAllocateInfo cbai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cbai.commandPool = cmdpool; cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cbai.commandBufferCount = 1;
    VkCommandBuffer cmd; vkAllocateCommandBuffers(dev, &cbai, &cmd);
    VkCommandBufferBeginInfo cbbi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    double record0 = now_ms();
    vkBeginCommandBuffer(cmd, &cbbi);
    for (int r = 0; r < reps; r++) {
        for (int pos = 0; pos < SEQ_T; pos++) {
            dispatch_elem(cmd, 3, 768, S_X_ALL + pos * 768, 0, S_X, 0);
            dispatch_elem(cmd, 0, 768, S_X, 0, S_H, 0);
            dispatch_matvec(cmd, 0, 2304, 768, 0);
            dispatch_attn(cmd, 0, pos);
            dispatch_attn(cmd, 1, pos);
            dispatch_matvec(cmd, 1, 768, 768, 1769472);
            dispatch_elem(cmd, 1, 768, S_X, S_O, S_X1, 0);
            dispatch_elem(cmd, 0, 768, S_X1, 0, S_H, 768);
            dispatch_matvec(cmd, 2, 4096, 768, 2359296);
            dispatch_elem(cmd, 2, 2048, S_GATE, S_UP, S_ACT, 0);
            dispatch_matvec(cmd, 3, 768, 2048, 5505024);
            dispatch_elem(cmd, 1, 768, S_X1, S_DOWN, S_X2_ALL + pos * 768, 0);
        }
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
    printf("DECODE_RECORD reps=%d ms=%.3f dispatches=%d\n", reps, record_ms, reps * SEQ_T * 12);
    printf("DECODE_TIME reps=%d ms_per_seq=%.3f ms_per_position=%.3f\n",
           reps, elapsed / reps, elapsed / reps / SEQ_T);
    float *actf = act.mapped;
    double mx = 0, e;
    e = compare(argv[5], "x2", actf + S_X2_ALL, SEQ_T * 768); if (e > mx) mx = e;
    e = compare(argv[5], "kc", kc.mapped, 6 * CAP * 128); if (e > mx) mx = e;
    e = compare(argv[5], "vc", vc.mapped, 6 * CAP * 128); if (e > mx) mx = e;
    printf("DECODE_OVERALL_MAX_ABS_ERR %.8f\n", mx);
    return mx > 0.002 ? 1 : 0;
}
