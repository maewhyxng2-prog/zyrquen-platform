#!/usr/bin/env python3
"""
ZYRQUEN GPU probe (Termux / Mali / Vulkan compute).

This does NOT run the model on GPU. It answers the gate question first:
can Vulkan compute on this Mali beat the current NumPy CPU path on the
exact matrix shapes ZYRQUEN uses?

  cache/prefill matmul : 1760x768 @ 768x2048   (gate/up, batch 16 cache)
                         1760x2048 @ 2048x768  (down)
  decode matvec        : 2048x768 and 768x2048 (one token, weight-bound)

CPU reference from measured runs:
  trunk cache ~42 GFLOP/example in ~10.6 s  -> ~4 GFLOPS
  decode 2.7-3.44 tok/s reading 794 MB FP32 -> ~2.1-2.7 GB/s

Needs in Termux:
  pkg install clang vulkan-headers vulkan-loader-android vulkan-tools shaderc
(glslang from `pkg install glslang` also works for shader compilation.)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

MATMUL_GLSL = r"""
#version 450
layout(local_size_x = 16, local_size_y = 16) in;
layout(set = 0, binding = 0) readonly buffer ABuf { float A[]; };
layout(set = 0, binding = 1) readonly buffer BBuf { float B[]; };
layout(set = 0, binding = 2) writeonly buffer CBuf { float C[]; };
layout(push_constant) uniform Push { uint M; uint N; uint K; } pc;

shared float As[16][16];
shared float Bs[16][16];

void main() {
    uint row = gl_WorkGroupID.y * 16u + gl_LocalInvocationID.y;
    uint col = gl_WorkGroupID.x * 16u + gl_LocalInvocationID.x;
    uint lx = gl_LocalInvocationID.x;
    uint ly = gl_LocalInvocationID.y;
    float sum = 0.0;
    for (uint tile = 0u; tile < pc.K; tile += 16u) {
        As[ly][lx] = (row < pc.M && tile + lx < pc.K)
            ? A[row * pc.K + tile + lx] : 0.0;
        Bs[ly][lx] = (tile + ly < pc.K && col < pc.N)
            ? B[(tile + ly) * pc.N + col] : 0.0;
        barrier();
        for (uint i = 0u; i < 16u; ++i) {
            sum += As[ly][i] * Bs[i][lx];
        }
        barrier();
    }
    if (row < pc.M && col < pc.N) {
        C[row * pc.N + col] = sum;
    }
}
"""

MATVEC_GLSL = r"""
#version 450
layout(local_size_x = 64) in;
layout(set = 0, binding = 0) readonly buffer WBuf { float W[]; };
layout(set = 0, binding = 1) readonly buffer XBuf { float X[]; };
layout(set = 0, binding = 2) writeonly buffer YBuf { float Y[]; };
layout(push_constant) uniform Push { uint rows; uint cols; } pc;

shared float partial[64];

void main() {
    uint row = gl_WorkGroupID.x;
    uint tid = gl_LocalInvocationID.x;
    float sum = 0.0;
    for (uint c = tid; c < pc.cols; c += 64u) {
        sum += W[row * pc.cols + c] * X[c];
    }
    partial[tid] = sum;
    barrier();
    for (uint stride = 32u; stride > 0u; stride >>= 1u) {
        if (tid < stride) {
            partial[tid] += partial[tid + stride];
        }
        barrier();
    }
    if (tid == 0u) {
        Y[row] = partial[0];
    }
}
"""

MATMUL_RB_GLSL = r"""
#version 450
layout(local_size_x = 16, local_size_y = 16) in;
layout(set = 0, binding = 0) readonly buffer ABuf { float A[]; };
layout(set = 0, binding = 1) readonly buffer BBuf { float B[]; };
layout(set = 0, binding = 2) writeonly buffer CBuf { float C[]; };
layout(push_constant) uniform Push { uint M; uint N; uint K; } pc;

// 64x64 output tile, each thread owns a 4x4 register block.
shared float As[64][17];
shared float Bs[16][65];

void main() {
    uint lx = gl_LocalInvocationID.x;
    uint ly = gl_LocalInvocationID.y;
    uint tid = ly * 16u + lx;
    uint block_row = gl_WorkGroupID.y * 64u;
    uint block_col = gl_WorkGroupID.x * 64u;
    float acc00 = 0.0, acc01 = 0.0, acc02 = 0.0, acc03 = 0.0;
    float acc10 = 0.0, acc11 = 0.0, acc12 = 0.0, acc13 = 0.0;
    float acc20 = 0.0, acc21 = 0.0, acc22 = 0.0, acc23 = 0.0;
    float acc30 = 0.0, acc31 = 0.0, acc32 = 0.0, acc33 = 0.0;
    for (uint tile = 0u; tile < pc.K; tile += 16u) {
        for (uint i = 0u; i < 4u; ++i) {
            uint idx = tid + i * 256u;
            uint r = idx / 16u;
            uint c = idx % 16u;
            uint grow = block_row + r;
            As[r][c] = (grow < pc.M && tile + c < pc.K)
                ? A[grow * pc.K + tile + c] : 0.0;
            uint br = idx / 64u;
            uint bc = idx % 64u;
            uint gcol = block_col + bc;
            Bs[br][bc] = (tile + br < pc.K && gcol < pc.N)
                ? B[(tile + br) * pc.N + gcol] : 0.0;
        }
        barrier();
        for (uint kk = 0u; kk < 16u; ++kk) {
            float a0 = As[ly * 4u + 0u][kk];
            float a1 = As[ly * 4u + 1u][kk];
            float a2 = As[ly * 4u + 2u][kk];
            float a3 = As[ly * 4u + 3u][kk];
            float b0 = Bs[kk][lx * 4u + 0u];
            float b1 = Bs[kk][lx * 4u + 1u];
            float b2 = Bs[kk][lx * 4u + 2u];
            float b3 = Bs[kk][lx * 4u + 3u];
            acc00 += a0 * b0; acc01 += a0 * b1;
            acc02 += a0 * b2; acc03 += a0 * b3;
            acc10 += a1 * b0; acc11 += a1 * b1;
            acc12 += a1 * b2; acc13 += a1 * b3;
            acc20 += a2 * b0; acc21 += a2 * b1;
            acc22 += a2 * b2; acc23 += a2 * b3;
            acc30 += a3 * b0; acc31 += a3 * b1;
            acc32 += a3 * b2; acc33 += a3 * b3;
        }
        barrier();
    }
    uint row = block_row + ly * 4u;
    uint col = block_col + lx * 4u;
    if (row + 0u < pc.M && col + 0u < pc.N) C[(row + 0u) * pc.N + col + 0u] = acc00;
    if (row + 0u < pc.M && col + 1u < pc.N) C[(row + 0u) * pc.N + col + 1u] = acc01;
    if (row + 0u < pc.M && col + 2u < pc.N) C[(row + 0u) * pc.N + col + 2u] = acc02;
    if (row + 0u < pc.M && col + 3u < pc.N) C[(row + 0u) * pc.N + col + 3u] = acc03;
    if (row + 1u < pc.M && col + 0u < pc.N) C[(row + 1u) * pc.N + col + 0u] = acc10;
    if (row + 1u < pc.M && col + 1u < pc.N) C[(row + 1u) * pc.N + col + 1u] = acc11;
    if (row + 1u < pc.M && col + 2u < pc.N) C[(row + 1u) * pc.N + col + 2u] = acc12;
    if (row + 1u < pc.M && col + 3u < pc.N) C[(row + 1u) * pc.N + col + 3u] = acc13;
    if (row + 2u < pc.M && col + 0u < pc.N) C[(row + 2u) * pc.N + col + 0u] = acc20;
    if (row + 2u < pc.M && col + 1u < pc.N) C[(row + 2u) * pc.N + col + 1u] = acc21;
    if (row + 2u < pc.M && col + 2u < pc.N) C[(row + 2u) * pc.N + col + 2u] = acc22;
    if (row + 2u < pc.M && col + 3u < pc.N) C[(row + 2u) * pc.N + col + 3u] = acc23;
    if (row + 3u < pc.M && col + 0u < pc.N) C[(row + 3u) * pc.N + col + 0u] = acc30;
    if (row + 3u < pc.M && col + 1u < pc.N) C[(row + 3u) * pc.N + col + 1u] = acc31;
    if (row + 3u < pc.M && col + 2u < pc.N) C[(row + 3u) * pc.N + col + 2u] = acc32;
    if (row + 3u < pc.M && col + 3u < pc.N) C[(row + 3u) * pc.N + col + 3u] = acc33;
}
"""

MATVEC4_GLSL = r"""
#version 450
layout(local_size_x = 64) in;
layout(set = 0, binding = 0) readonly buffer WBuf { vec4 W[]; };
layout(set = 0, binding = 1) readonly buffer XBuf { vec4 X[]; };
layout(set = 0, binding = 2) writeonly buffer YBuf { float Y[]; };
layout(push_constant) uniform Push { uint rows; uint cols; } pc;

shared float partial[64];

void main() {
    uint row = gl_WorkGroupID.x;
    uint tid = gl_LocalInvocationID.x;
    uint cols4 = pc.cols / 4u;
    float sum = 0.0;
    for (uint c = tid; c < cols4; c += 64u) {
        sum += dot(W[row * cols4 + c], X[c]);
    }
    partial[tid] = sum;
    barrier();
    for (uint stride = 32u; stride > 0u; stride >>= 1u) {
        if (tid < stride) {
            partial[tid] += partial[tid + stride];
        }
        barrier();
    }
    if (tid == 0u) {
        Y[row] = partial[0];
    }
}
"""

PROBE_C = r"""
#include <vulkan/vulkan.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static VkDevice g_device;
static VkQueue g_queue;
static VkCommandPool g_cmd_pool;
static VkDescriptorSetLayout g_set_layout;
static VkDescriptorPool g_desc_pool;

static void check(VkResult r, const char *what) {
    if (r != VK_SUCCESS) {
        fprintf(stderr, "VULKAN_ERROR %s result=%d\n", what, (int)r);
        exit(2);
    }
}

typedef struct {
    VkBuffer buf;
    VkDeviceMemory mem;
    void *ptr;
    VkDeviceSize size;
} Buffer;

typedef struct { uint32_t m, n, k; } MatmulPush;
typedef struct { uint32_t rows, cols; } MatvecPush;

static uint32_t find_memory_type(VkPhysicalDevice phys, uint32_t type_bits,
                                 VkMemoryPropertyFlags flags) {
    VkPhysicalDeviceMemoryProperties props;
    vkGetPhysicalDeviceMemoryProperties(phys, &props);
    for (uint32_t i = 0; i < props.memoryTypeCount; ++i) {
        if ((type_bits & (1u << i)) &&
            (props.memoryTypes[i].propertyFlags & flags) == flags) {
            return i;
        }
    }
    return UINT32_MAX;
}

static Buffer create_buffer(VkPhysicalDevice phys, VkDeviceSize size) {
    Buffer b;
    memset(&b, 0, sizeof(b));
    b.size = size;
    VkBufferCreateInfo ci = {0};
    ci.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
    ci.size = size;
    ci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    ci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    check(vkCreateBuffer(g_device, &ci, NULL, &b.buf), "vkCreateBuffer");
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(g_device, b.buf, &req);
    VkMemoryPropertyFlags want =
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t type = find_memory_type(
        phys, req.memoryTypeBits, want | VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    if (type == UINT32_MAX) {
        type = find_memory_type(phys, req.memoryTypeBits, want);
    }
    if (type == UINT32_MAX) {
        fprintf(stderr, "VULKAN_ERROR no host-visible coherent memory type\n");
        exit(2);
    }
    VkMemoryAllocateInfo ai = {0};
    ai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    ai.allocationSize = req.size;
    ai.memoryTypeIndex = type;
    check(vkAllocateMemory(g_device, &ai, NULL, &b.mem), "vkAllocateMemory");
    check(vkBindBufferMemory(g_device, b.buf, b.mem, 0), "vkBindBufferMemory");
    check(vkMapMemory(g_device, b.mem, 0, size, 0, &b.ptr), "vkMapMemory");
    return b;
}

static void destroy_buffer(Buffer *b) {
    if (b->ptr) vkUnmapMemory(g_device, b->mem);
    if (b->buf) vkDestroyBuffer(g_device, b->buf, NULL);
    if (b->mem) vkFreeMemory(g_device, b->mem, NULL);
    memset(b, 0, sizeof(*b));
}

static uint32_t *load_spv(const char *path, size_t *out_size) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(2); }
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint32_t *data = (uint32_t *)malloc((size_t)size);
    if (fread(data, 1, (size_t)size, f) != (size_t)size) {
        fprintf(stderr, "short read %s\n", path);
        exit(2);
    }
    fclose(f);
    *out_size = (size_t)size;
    return data;
}

static void create_pipeline(const char *spv_path, uint32_t push_size,
                            VkPipeline *pipeline, VkPipelineLayout *layout) {
    size_t code_size = 0;
    uint32_t *code = load_spv(spv_path, &code_size);
    VkShaderModuleCreateInfo sm = {0};
    sm.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO;
    sm.codeSize = code_size;
    sm.pCode = code;
    VkShaderModule module;
    check(vkCreateShaderModule(g_device, &sm, NULL, &module),
          "vkCreateShaderModule");
    free(code);

    VkPushConstantRange range = {0};
    range.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
    range.offset = 0;
    range.size = push_size;
    VkPipelineLayoutCreateInfo li = {0};
    li.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO;
    li.setLayoutCount = 1;
    li.pSetLayouts = &g_set_layout;
    li.pushConstantRangeCount = 1;
    li.pPushConstantRanges = &range;
    check(vkCreatePipelineLayout(g_device, &li, NULL, layout),
          "vkCreatePipelineLayout");

    VkComputePipelineCreateInfo ci = {0};
    ci.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO;
    ci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    ci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    ci.stage.module = module;
    ci.stage.pName = "main";
    ci.layout = *layout;
    check(vkCreateComputePipelines(g_device, VK_NULL_HANDLE, 1, &ci, NULL,
                                   pipeline),
          "vkCreateComputePipelines");
    vkDestroyShaderModule(g_device, module, NULL);
}

static VkDescriptorSet alloc_set(Buffer bufs[3]) {
    VkDescriptorSet set;
    VkDescriptorSetAllocateInfo ai = {0};
    ai.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO;
    ai.descriptorPool = g_desc_pool;
    ai.descriptorSetCount = 1;
    ai.pSetLayouts = &g_set_layout;
    check(vkAllocateDescriptorSets(g_device, &ai, &set),
          "vkAllocateDescriptorSets");
    VkDescriptorBufferInfo infos[3];
    VkWriteDescriptorSet writes[3];
    for (int i = 0; i < 3; ++i) {
        infos[i].buffer = bufs[i].buf;
        infos[i].offset = 0;
        infos[i].range = bufs[i].size;
        memset(&writes[i], 0, sizeof(writes[i]));
        writes[i].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET;
        writes[i].dstSet = set;
        writes[i].dstBinding = (uint32_t)i;
        writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = &infos[i];
    }
    vkUpdateDescriptorSets(g_device, 3, writes, 0, NULL);
    return set;
}

static double run_timed(VkPipeline pipeline, VkPipelineLayout layout,
                        VkDescriptorSet set, const void *push,
                        uint32_t push_size, uint32_t gx, uint32_t gy,
                        uint32_t repeat) {
    VkCommandBuffer cmd;
    VkCommandBufferAllocateInfo ai = {0};
    ai.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    ai.commandPool = g_cmd_pool;
    ai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    ai.commandBufferCount = 1;
    check(vkAllocateCommandBuffers(g_device, &ai, &cmd),
          "vkAllocateCommandBuffers");
    VkCommandBufferBeginInfo bi = {0};
    bi.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
    bi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    check(vkBeginCommandBuffer(cmd, &bi), "vkBeginCommandBuffer");
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1,
                            &set, 0, NULL);
    vkCmdPushConstants(cmd, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, push_size,
                       push);
    for (uint32_t r = 0; r < repeat; ++r) {
        vkCmdDispatch(cmd, gx, gy, 1);
        if (r + 1 < repeat) {
            VkMemoryBarrier barrier = {0};
            barrier.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER;
            barrier.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
            barrier.dstAccessMask = VK_ACCESS_SHADER_READ_BIT;
            vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                                 VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1,
                                 &barrier, 0, NULL, 0, NULL);
        }
    }
    check(vkEndCommandBuffer(cmd), "vkEndCommandBuffer");

    VkFence fence;
    VkFenceCreateInfo fi = {0};
    fi.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO;
    check(vkCreateFence(g_device, &fi, NULL, &fence), "vkCreateFence");
    VkSubmitInfo si = {0};
    si.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    si.commandBufferCount = 1;
    si.pCommandBuffers = &cmd;
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    check(vkQueueSubmit(g_queue, 1, &si, fence), "vkQueueSubmit");
    check(vkWaitForFences(g_device, 1, &fence, VK_TRUE, UINT64_MAX),
          "vkWaitForFences");
    clock_gettime(CLOCK_MONOTONIC, &t1);
    vkDestroyFence(g_device, fence, NULL);
    vkFreeCommandBuffers(g_device, g_cmd_pool, 1, &cmd);
    return (double)(t1.tv_sec - t0.tv_sec) +
           (double)(t1.tv_nsec - t0.tv_nsec) / 1e9;
}

static void fill_pattern(float *p, size_t n, int seed) {
    for (size_t i = 0; i < n; ++i) {
        p[i] = (float)((int)((i * 37u + (size_t)seed) % 17u) - 8) * 0.0625f;
    }
}

static double verify_matmul(const float *A, const float *B, const float *C,
                            uint32_t M, uint32_t N, uint32_t K) {
    uint32_t rows[4] = {0, M / 2, M - 1, 123u % M};
    uint32_t cols[4] = {0, N / 2, N - 1, 456u % N};
    double worst = 0.0;
    for (int s = 0; s < 4; ++s) {
        double ref = 0.0;
        for (uint32_t k = 0; k < K; ++k) {
            ref += (double)A[rows[s] * K + k] * (double)B[k * N + cols[s]];
        }
        double err = fabs(ref - (double)C[rows[s] * N + cols[s]]);
        if (err > worst) worst = err;
    }
    return worst;
}

static double verify_matvec(const float *W, const float *X, const float *Y,
                            uint32_t rows, uint32_t cols) {
    uint32_t sample[3] = {0, rows / 2, rows - 1};
    double worst = 0.0;
    for (int s = 0; s < 3; ++s) {
        double ref = 0.0;
        for (uint32_t c = 0; c < cols; ++c) {
            ref += (double)W[sample[s] * cols + c] * (double)X[c];
        }
        double err = fabs(ref - (double)Y[sample[s]]);
        if (err > worst) worst = err;
    }
    return worst;
}

int main(int argc, char **argv) {
    if (argc < 5) {
        fprintf(stderr, "usage: %s matmul.spv matvec.spv matmul_rb.spv matvec4.spv\n", argv[0]);
        return 2;
    }
    VkApplicationInfo app = {0};
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.pApplicationName = "zyrquen_gpu_probe";
    app.apiVersion = VK_API_VERSION_1_0;
    VkInstanceCreateInfo ici = {0};
    ici.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    ici.pApplicationInfo = &app;
    VkInstance instance;
    VkResult r = vkCreateInstance(&ici, NULL, &instance);
    if (r != VK_SUCCESS) {
        printf("GPU_PROBE_FAIL vkCreateInstance result=%d "
               "(no Vulkan ICD reachable from Termux)\n", (int)r);
        return 3;
    }
    uint32_t dev_count = 0;
    check(vkEnumeratePhysicalDevices(instance, &dev_count, NULL),
          "vkEnumeratePhysicalDevices(count)");
    printf("VULKAN_DEVICES %u\n", dev_count);
    if (dev_count == 0) {
        printf("GPU_PROBE_FAIL no physical device enumerated\n");
        return 3;
    }
    VkPhysicalDevice *devs =
        (VkPhysicalDevice *)malloc(sizeof(VkPhysicalDevice) * dev_count);
    check(vkEnumeratePhysicalDevices(instance, &dev_count, devs),
          "vkEnumeratePhysicalDevices");

    VkPhysicalDevice phys = VK_NULL_HANDLE;
    uint32_t queue_family = UINT32_MAX;
    int best_score = -1;
    for (uint32_t d = 0; d < dev_count; ++d) {
        VkPhysicalDeviceProperties props;
        vkGetPhysicalDeviceProperties(devs[d], &props);
        printf("DEVICE %u name=%s type=%d api=%u.%u.%u driver=0x%x "
               "vendor=0x%x device=0x%x\n",
               d, props.deviceName, (int)props.deviceType,
               VK_VERSION_MAJOR(props.apiVersion),
               VK_VERSION_MINOR(props.apiVersion),
               VK_VERSION_PATCH(props.apiVersion), props.driverVersion,
               props.vendorID, props.deviceID);
        uint32_t qcount = 0;
        vkGetPhysicalDeviceQueueFamilyProperties(devs[d], &qcount, NULL);
        VkQueueFamilyProperties *queues =
            (VkQueueFamilyProperties *)malloc(sizeof(*queues) * qcount);
        vkGetPhysicalDeviceQueueFamilyProperties(devs[d], &qcount, queues);
        for (uint32_t q = 0; q < qcount; ++q) {
            printf("  QUEUE %u flags=0x%x count=%u\n", q,
                   queues[q].queueFlags, queues[q].queueCount);
            if (queues[q].queueFlags & VK_QUEUE_COMPUTE_BIT) {
                int score = (props.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ||
                             props.deviceType == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU)
                                ? 2 : 1;
                if (score > best_score) {
                    best_score = score;
                    phys = devs[d];
                    queue_family = q;
                }
            }
        }
        free(queues);
    }
    if (phys == VK_NULL_HANDLE) {
        printf("GPU_PROBE_FAIL no compute queue\n");
        return 3;
    }
    VkPhysicalDeviceProperties props;
    vkGetPhysicalDeviceProperties(phys, &props);
    printf("SELECTED %s queue_family=%u\n", props.deviceName, queue_family);
    VkPhysicalDeviceMemoryProperties mem_props;
    vkGetPhysicalDeviceMemoryProperties(phys, &mem_props);
    for (uint32_t i = 0; i < mem_props.memoryHeapCount; ++i) {
        printf("  HEAP %u size_mb=%llu flags=0x%x\n", i,
               (unsigned long long)(mem_props.memoryHeaps[i].size / 1048576u),
               mem_props.memoryHeaps[i].flags);
    }
    for (uint32_t i = 0; i < mem_props.memoryTypeCount; ++i) {
        printf("  MEMTYPE %u heap=%u flags=0x%x\n", i,
               mem_props.memoryTypes[i].heapIndex,
               mem_props.memoryTypes[i].propertyFlags);
    }

    float priority = 1.0f;
    VkDeviceQueueCreateInfo qci = {0};
    qci.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
    qci.queueFamilyIndex = queue_family;
    qci.queueCount = 1;
    qci.pQueuePriorities = &priority;
    VkDeviceCreateInfo dci = {0};
    dci.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
    dci.queueCreateInfoCount = 1;
    dci.pQueueCreateInfos = &qci;
    check(vkCreateDevice(phys, &dci, NULL, &g_device), "vkCreateDevice");
    vkGetDeviceQueue(g_device, queue_family, 0, &g_queue);

    VkCommandPoolCreateInfo cpi = {0};
    cpi.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    cpi.queueFamilyIndex = queue_family;
    check(vkCreateCommandPool(g_device, &cpi, NULL, &g_cmd_pool),
          "vkCreateCommandPool");

    VkDescriptorSetLayoutBinding bindings[3];
    for (int i = 0; i < 3; ++i) {
        memset(&bindings[i], 0, sizeof(bindings[i]));
        bindings[i].binding = (uint32_t)i;
        bindings[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        bindings[i].descriptorCount = 1;
        bindings[i].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
    }
    VkDescriptorSetLayoutCreateInfo sli = {0};
    sli.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO;
    sli.bindingCount = 3;
    sli.pBindings = bindings;
    check(vkCreateDescriptorSetLayout(g_device, &sli, NULL, &g_set_layout),
          "vkCreateDescriptorSetLayout");
    VkDescriptorPoolSize pool_size = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 24};
    VkDescriptorPoolCreateInfo dpi = {0};
    dpi.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO;
    dpi.flags = VK_DESCRIPTOR_POOL_CREATE_FREE_DESCRIPTOR_SET_BIT;
    dpi.maxSets = 8;
    dpi.poolSizeCount = 1;
    dpi.pPoolSizes = &pool_size;
    check(vkCreateDescriptorPool(g_device, &dpi, NULL, &g_desc_pool),
          "vkCreateDescriptorPool");

    VkPipeline matmul_pipe, matvec_pipe, matmul_rb_pipe, matvec4_pipe;
    VkPipelineLayout matmul_layout, matvec_layout;
    VkPipelineLayout matmul_rb_layout, matvec4_layout;
    create_pipeline(argv[1], sizeof(MatmulPush), &matmul_pipe, &matmul_layout);
    create_pipeline(argv[2], sizeof(MatvecPush), &matvec_pipe, &matvec_layout);
    create_pipeline(argv[3], sizeof(MatmulPush), &matmul_rb_pipe,
                    &matmul_rb_layout);
    create_pipeline(argv[4], sizeof(MatvecPush), &matvec4_pipe,
                    &matvec4_layout);
    printf("PIPELINES_OK\n");
    fflush(stdout);

    struct { const char *name; uint32_t m, n, k, repeat, tile;
             VkPipeline pipe; VkPipelineLayout layout; } mm[4] = {
        {"cache_gate_up_t16", 1760, 2048, 768, 5, 16,
         matmul_pipe, matmul_layout},
        {"cache_gate_up_rb64", 1760, 2048, 768, 5, 64,
         matmul_rb_pipe, matmul_rb_layout},
        {"cache_down_t16", 1760, 768, 2048, 5, 16,
         matmul_pipe, matmul_layout},
        {"cache_down_rb64", 1760, 768, 2048, 5, 64,
         matmul_rb_pipe, matmul_rb_layout},
    };
    for (int i = 0; i < 4; ++i) {
        Buffer bufs[3];
        bufs[0] = create_buffer(phys, (VkDeviceSize)mm[i].m * mm[i].k * 4u);
        bufs[1] = create_buffer(phys, (VkDeviceSize)mm[i].k * mm[i].n * 4u);
        bufs[2] = create_buffer(phys, (VkDeviceSize)mm[i].m * mm[i].n * 4u);
        fill_pattern((float *)bufs[0].ptr, (size_t)mm[i].m * mm[i].k, 3);
        fill_pattern((float *)bufs[1].ptr, (size_t)mm[i].k * mm[i].n, 11);
        memset(bufs[2].ptr, 0, (size_t)bufs[2].size);
        VkDescriptorSet set = alloc_set(bufs);
        MatmulPush push = {mm[i].m, mm[i].n, mm[i].k};
        uint32_t gx = (mm[i].n + mm[i].tile - 1u) / mm[i].tile;
        uint32_t gy = (mm[i].m + mm[i].tile - 1u) / mm[i].tile;
        (void)run_timed(mm[i].pipe, mm[i].layout, set, &push, sizeof(push),
                        gx, gy, 1);
        double sec = run_timed(mm[i].pipe, mm[i].layout, set, &push,
                               sizeof(push), gx, gy, mm[i].repeat);
        double gflop = 2.0 * mm[i].m * mm[i].n * mm[i].k * mm[i].repeat / 1e9;
        double err = verify_matmul((float *)bufs[0].ptr, (float *)bufs[1].ptr,
                                   (float *)bufs[2].ptr, mm[i].m, mm[i].n,
                                   mm[i].k);
        printf("GPU_MATMUL %s M=%u N=%u K=%u repeat=%u time=%.3fs "
               "gflops=%.2f verify_max_err=%.6f\n",
               mm[i].name, mm[i].m, mm[i].n, mm[i].k, mm[i].repeat, sec,
               gflop / sec, err);
        fflush(stdout);
        vkFreeDescriptorSets(g_device, g_desc_pool, 1, &set);
        for (int b = 0; b < 3; ++b) destroy_buffer(&bufs[b]);
    }

    struct { const char *name; uint32_t rows, cols, repeat;
             VkPipeline pipe; VkPipelineLayout layout; } mv[4] = {
        {"decode_gate_up_scalar", 2048, 768, 500, matvec_pipe, matvec_layout},
        {"decode_gate_up_vec4", 2048, 768, 500, matvec4_pipe, matvec4_layout},
        {"decode_down_scalar", 768, 2048, 500, matvec_pipe, matvec_layout},
        {"decode_down_vec4", 768, 2048, 500, matvec4_pipe, matvec4_layout},
    };
    for (int i = 0; i < 4; ++i) {
        Buffer bufs[3];
        bufs[0] = create_buffer(phys, (VkDeviceSize)mv[i].rows * mv[i].cols * 4u);
        bufs[1] = create_buffer(phys, (VkDeviceSize)mv[i].cols * 4u);
        bufs[2] = create_buffer(phys, (VkDeviceSize)mv[i].rows * 4u);
        fill_pattern((float *)bufs[0].ptr, (size_t)mv[i].rows * mv[i].cols, 7);
        fill_pattern((float *)bufs[1].ptr, mv[i].cols, 13);
        memset(bufs[2].ptr, 0, (size_t)bufs[2].size);
        VkDescriptorSet set = alloc_set(bufs);
        MatvecPush push = {mv[i].rows, mv[i].cols};
        (void)run_timed(mv[i].pipe, mv[i].layout, set, &push, sizeof(push),
                        mv[i].rows, 1, 20);
        double sec = run_timed(mv[i].pipe, mv[i].layout, set, &push,
                               sizeof(push), mv[i].rows, 1, mv[i].repeat);
        double gb = (double)mv[i].rows * mv[i].cols * 4.0 * mv[i].repeat / 1e9;
        double err = verify_matvec((float *)bufs[0].ptr, (float *)bufs[1].ptr,
                                   (float *)bufs[2].ptr, mv[i].rows, mv[i].cols);
        printf("GPU_MATVEC %s rows=%u cols=%u repeat=%u time=%.3fs "
               "weight_gb_s=%.2f verify_max_err=%.6f\n",
               mv[i].name, mv[i].rows, mv[i].cols, mv[i].repeat, sec,
               gb / sec, err);
        fflush(stdout);
        vkFreeDescriptorSets(g_device, g_desc_pool, 1, &set);
        for (int b = 0; b < 3; ++b) destroy_buffer(&bufs[b]);
    }

    printf("GPU_PROBE_DONE cpu_reference cache_gflops~4 decode_gb_s~2.1-2.7\n");
    vkDestroyPipeline(g_device, matmul_pipe, NULL);
    vkDestroyPipeline(g_device, matvec_pipe, NULL);
    vkDestroyPipeline(g_device, matmul_rb_pipe, NULL);
    vkDestroyPipeline(g_device, matvec4_pipe, NULL);
    vkDestroyPipelineLayout(g_device, matmul_layout, NULL);
    vkDestroyPipelineLayout(g_device, matvec_layout, NULL);
    vkDestroyPipelineLayout(g_device, matmul_rb_layout, NULL);
    vkDestroyPipelineLayout(g_device, matvec4_layout, NULL);
    vkDestroyDescriptorPool(g_device, g_desc_pool, NULL);
    vkDestroyDescriptorSetLayout(g_device, g_set_layout, NULL);
    vkDestroyCommandPool(g_device, g_cmd_pool, NULL);
    vkDestroyDevice(g_device, NULL);
    free(devs);
    vkDestroyInstance(instance, NULL);
    return 0;
}
"""


def run(cmd: list[str], cwd: Path) -> int:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=str(cwd)).returncode


def main() -> int:
    work = Path.home() / "zyrquen_termux" / "gpu_probe"
    work.mkdir(parents=True, exist_ok=True)
    (work / "matmul.comp").write_text(MATMUL_GLSL, encoding="utf-8")
    (work / "matvec.comp").write_text(MATVEC_GLSL, encoding="utf-8")
    (work / "matmul_rb.comp").write_text(MATMUL_RB_GLSL, encoding="utf-8")
    (work / "matvec4.comp").write_text(MATVEC4_GLSL, encoding="utf-8")
    (work / "probe.c").write_text(PROBE_C, encoding="utf-8")
    print(f"GPU_PROBE_DIR {work}")

    glslc = shutil.which("glslc")
    glslang = shutil.which("glslangValidator")
    compiler = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc") \
        or shutil.which("gcc")
    missing = []
    if not glslc and not glslang:
        missing.append("shaderc (or glslang)")
    if not compiler:
        missing.append("clang")
    if missing:
        print("MISSING_TOOLS", ", ".join(missing))
        print("INSTALL pkg install clang vulkan-headers vulkan-loader-android "
              "vulkan-tools shaderc")
        return 2

    for name in ("matmul", "matvec", "matmul_rb", "matvec4"):
        if glslc:
            rc = run([glslc, "-O", f"{name}.comp", "-o", f"{name}.spv"], work)
        else:
            rc = run([glslang, "-V", f"{name}.comp", "-o", f"{name}.spv"], work)
        if rc != 0:
            print(f"SHADER_COMPILE_FAIL {name} rc={rc}")
            return rc

    rc = run([compiler, "-O2", "-std=c11", "probe.c", "-o",
              "zyrquen_gpu_probe", "-lvulkan", "-lm"], work)
    if rc != 0:
        print(f"C_COMPILE_FAIL rc={rc}")
        print("INSTALL pkg install clang vulkan-headers vulkan-loader-android "
              "vulkan-tools shaderc")
        return rc

    print("CPU_REFERENCE cache_gflops~4 decode_weight_gb_s~2.1-2.7")
    return run(["./zyrquen_gpu_probe", "matmul.spv", "matvec.spv",
                "matmul_rb.spv", "matvec4.spv"], work)


if __name__ == "__main__":
    raise SystemExit(main())
